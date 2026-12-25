
from telegram import Update, ReplyKeyboardRemove, ReplyKeyboardMarkup
from telegram.ext import Application, CommandHandler, ContextTypes, ConversationHandler, MessageHandler, CallbackQueryHandler, filters
from database_helper import DbHandler
from telegraph import Telegraph
from comic_vine import ComicVine
from time_helper import Date
from dotenv import load_dotenv
from datetime import datetime
import json, csv, io, os, logging, asyncio

load_dotenv('keys.env')
BOT_TOKEN = os.getenv('BOT_KEY')
# BACKEND_API_URL = "https://eyemanowar.pythonanywhere.com/api/latest-releases"

ASK_SERIES, ASK_MORE = range(2)

logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

class Bot:

    def __init__(self):
        self.db = DbHandler()
        self.db.init_db()
        self.comicvine = ComicVine()
        self.tg = Telegraph()
        self.date = Date()
        self.settings_menu = ReplyKeyboardMarkup(
            [
                ["📋 List", "➕ Add", "➖ Remove"],
                ["⚙️ Filter mode"],
                ["⬅ Back"]
             ],
            resize_keyboard=True,
            # one_time_keyboard=True,
            input_field_placeholder="Choose an action"
        )
        self.main_menu = ReplyKeyboardMarkup(
            [["📅 Releases", "⚙️ Settings"]],
            resize_keyboard=True,
            # one_time_keyboard=True,
            input_field_placeholder="Choose an action"
        )
        self.yes_no = ReplyKeyboardMarkup(
            [["Yes", "No"]],
            resize_keyboard=True,
            one_time_keyboard=True,
        )
        self.filter_menu = ReplyKeyboardMarkup(
            [
                ["⭐ List + First", "🌐 All Series"],
                ["📖 Reading List", "🆕 First Issues"],
                ["⬅ Back To Settings"]
            ]
            ,
            resize_keyboard=True,
            # one_time_keyboard=True,
            input_field_placeholder="Choose an action"
        )
        self.greeting_message = """
📚 Comic release tracker

Track weekly comic releases, filtered to your taste.

MAIN MENU
📅 Releases — this week's pull list as a Telegraph link
⚙️ Settings — manage your list and filters

SETTINGS
📋 List — show your reading list
➕ Add — add series (type one per line, or upload .json/.csv)
➖ Remove — remove series (type or upload)
⚙️ Filter mode — choose what Releases shows you

FILTER MODES
📖 Reading List — only series you follow
🆕 First Issues — only new #1 debuts
⭐ List + First — your series + new debuts (default)
🌐 All Series — everything out this week

FILE FORMATS
• .json — object with series names as keys: {"batman": {}, "spider-man": {}}
• .csv — one series per row, first column (a "title" header row is skipped)
• text — one series name per line

Capitalization doesn't matter. After each add/remove, tap "Yes" to continue or "No" to finish.
"""

    async def on_error(self, update: Update, context: ContextTypes.DEFAULT_TYPE ):
        logger.error("Handler error", exc_info=context.error)
        if isinstance(update, Update) and update.effective_message:
            await update.effective_message.reply_text("Something went wrong. Try again.")

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        self.db.add_user(user.id, user.username)
        await update.message.reply_text(f"Hi {user.username}!")
        await update.message.reply_text(self.greeting_message)
        await update.message.reply_text("Choose an option:", reply_markup=self.main_menu)

    async def list_series(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        reading_list = self.db.get_reading_list(user.id)
        if not reading_list:
            await update.message.reply_text(f"List is empty. Add series", reply_markup=self.main_menu)
        else:
            series = "\n".join(f"• {x}".title() for x in reading_list)
            await update.message.reply_text(f'Your list is:\n{series}', reply_markup=self.main_menu)

    async def start_add(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        context.user_data['mode'] = 'add'
        await update.message.reply_text("Type a series:")
        return ASK_SERIES

    async def start_remove(self,update: Update, context: ContextTypes.DEFAULT_TYPE):
        context.user_data['mode'] = 'remove'
        await update.message.reply_text("Type a series to remove:")
        return ASK_SERIES

    async def handling_document(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        doc = update.message.document
        if doc.file_size and doc.file_size > 1_000_000:
            await update.message.reply_text("File too large.")
            return ASK_SERIES
        file = await context.bot.get_file(doc.file_id)  # fetch file handle from Telegram
        content = await file.download_as_bytearray()
        try:
            text = content.decode('utf-8')
        except:
            await update.message.reply_text(f"Couldn't read the file")
            return ASK_SERIES
        name = (doc.file_name or "")

        if name.endswith(".json"):
            try:
                data = json.loads(text)
                if isinstance(data, dict):
                    series = data.keys()
                elif isinstance(data, list):
                    series = data
                else:
                    await update.message.reply_text(f"The json format is not recognized")
                    return ASK_SERIES
            except json.JSONDecodeError:
                await update.message.reply_text(f"Uploaded file is not valid JSON")
                return ASK_SERIES

        elif name.endswith(".csv"):
            comics = csv.reader(io.StringIO(text))
            series = []
            for comic in comics:
                if not comic:
                    continue
                if comic[0] in ('title', 'Title', 'Series', 'series', 'Ongoing', 'ongoing'):
                    continue
                series.append(comic[0])

        else:
            await update.message.reply_text("Please send a .json or .csv file")
            return ASK_SERIES
        if context.user_data['mode'] == 'add':
            processed_comics = self.db.add_many(user.id, series)
            await update.message.reply_text(f"Added {processed_comics} series.\nAdd more series?", reply_markup=self.yes_no)
            return ASK_MORE
        else:
            processed_comics = self.db.remove_many(user.id, series)
            await update.message.reply_text(f"Removed {processed_comics} series.\nRemove more series?", reply_markup=self.yes_no)
            return ASK_MORE

    async def handling_series(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        series = update.message.text.lower()
        if context.user_data['mode'] == 'add':
            processed_comics = self.db.add_many(user.id, series)
            await update.message.reply_text(f"Added {processed_comics} series.\nAdd more series?", reply_markup=self.yes_no)
            return ASK_MORE
        else:
            processed_comics = self.db.remove_many(user.id, series)
            await update.message.reply_text(f"Removed {processed_comics} series.\nRemove more series?", reply_markup=self.yes_no)
            return ASK_MORE

    async def handling_more(self,update: Update, context: ContextTypes.DEFAULT_TYPE):
        answer = update.message.text
        if answer == "Yes":
            if context.user_data['mode'] == 'add':
                await update.message.reply_text("Upload a JSON file or type a series to add:")
                return ASK_SERIES
            else:
                await update.message.reply_text("Type a series to remove:")
                return ASK_SERIES
        else:
            await update.message.reply_text("Done!", reply_markup=self.main_menu)
            return ConversationHandler.END

    async def cancel(self,update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text('Cancelled.', reply_markup=ReplyKeyboardRemove())
        return ConversationHandler.END

    async def get_new_releases(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        week = self.date.get_the_current_week()
        await update.message.reply_text("Getting new releases...")

        try:
            sections = await asyncio.to_thread(self.comicvine.get_new_issues, week, user.id)
        except (RuntimeError, AssertionError) as e:
            logger.error("fetch failed", exc_info=e)
            await update.message.reply_text("Couldn't reach the source. Try again later.")
            return

        if not sections:
            await update.message.reply_text("No releases this week for your filter.")
            return

        links = await asyncio.to_thread(self.tg.publish, sections)
        await update.message.reply_text(self.format_links(week, links))

    @staticmethod
    def format_links(week, links):
        """Build the message with links to every page of the digest."""
        if not any(url for _, url in links):
            return "Couldn't publish the digest. Try again later."
        start, end = (datetime.strptime(day, '%Y-%m-%d') for day in week)
        header = f"Your pull list for {start:%b} {start.day} – {end:%b} {end.day}:"
        if len(links) == 1:
            return f"{header}\n{links[0][1]}"
        lines = [f"{number}. {label}: {url or 'could not be published, try again later'}"
                 for number, (label, url) in enumerate(links, start=1)]
        return "\n".join([header, *lines])

    async def open_settings(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text("Choose settings:", reply_markup=self.settings_menu)

    async def back_to_main(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text("Back on main menu", reply_markup=self.main_menu)

    async def back_to_settings(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text("Back on settings menu", reply_markup=self.settings_menu)

    async def filter_settings(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text("Choose your filter:", reply_markup=self.filter_menu)

    async def set_mode(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        label = update.message.text
        mapping = {
            "📖 Reading List" : 'list',
            "🌐 All Series" : 'all',
            "🆕 First Issues" : "first",
            "⭐ List + First" : "list_and_first"
        }
        mode = mapping[label]
        self.db.set_filter_mode(update.effective_user.id, mode)
        await update.message.reply_text(f"Mode set to {label}. Back to settings", reply_markup=self.settings_menu)

def build_application(bot, token):
    """Create the Telegram application and connect every button and command to the bot."""
    actions = [
        (CommandHandler, "start", bot.start),
        (MessageHandler, filters.Text(["📅 Releases"]), bot.get_new_releases),
        (MessageHandler, filters.Text(["⚙️ Settings"]), bot.open_settings),
        (MessageHandler, filters.Text(["⬅ Back"]), bot.back_to_main),
        (MessageHandler, filters.Text(["⬅ Back To Settings"]), bot.back_to_settings),
        (MessageHandler, filters.Text(["⚙️ Filter mode"]), bot.filter_settings),
        (MessageHandler, filters.Text(["📖 Reading List", "🌐 All Series", "🆕 First Issues", "⭐ List + First"]), bot.set_mode),
        (MessageHandler, filters.Text(["📋 List"]), bot.list_series),
    ]
    menu_buttons = filters.Text([
        button.text
        for menu in (bot.main_menu, bot.settings_menu, bot.filter_menu)
        for row in menu.keyboard
        for button in row
    ])

    def ends_conversation(action):
        async def run(update, context):
            await action(update, context)
            return ConversationHandler.END
        return run

    handling_series = ConversationHandler(
        entry_points=[
            MessageHandler(filters.Text(["➕ Add"]), bot.start_add),
            MessageHandler(filters.Text(["➖ Remove"]), bot.start_remove),
        ],
        states={
            ASK_SERIES: [MessageHandler(filters.TEXT & ~filters.COMMAND & ~menu_buttons, bot.handling_series),
                         MessageHandler(filters.Document.FileExtension("json"), bot.handling_document),
                         MessageHandler(filters.Document.FileExtension("csv"), bot.handling_document),
                         ],
            ASK_MORE: [MessageHandler(filters.Text(["Yes", "No"]), bot.handling_more)]
        },
        # Any other menu button or /start leaves Add/Remove and does its own job.
        fallbacks=[CommandHandler("cancel", bot.cancel)]
                  + [handler(trigger, ends_conversation(action)) for handler, trigger, action in actions],
        allow_reentry=True,  # Add and Remove can be tapped while either one is already running
    )

    application = Application.builder().token(token).build()
    application.add_error_handler(bot.on_error)
    # Must come first, so an open Add/Remove sees menu buttons before the plain handlers do.
    application.add_handler(handling_series)
    for handler, trigger, action in actions:
        application.add_handler(handler(trigger, action))
    return application


def main() -> None:
    """Start the bot."""
    build_application(Bot(), BOT_TOKEN).run_polling()


if __name__ == "__main__":
    main()
