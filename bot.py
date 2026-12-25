
from telegram import Update, ReplyKeyboardRemove, ReplyKeyboardMarkup
from telegram.error import Forbidden
from telegram.ext import Application, CommandHandler, ContextTypes, ConversationHandler, MessageHandler, CallbackQueryHandler, filters
from database_helper import DbHandler
from telegraph import Telegraph
from releases import Releases, credit_nodes
from time_helper import Date
from dotenv import load_dotenv
from datetime import datetime, time
from zoneinfo import ZoneInfo
import json, csv, io, os, logging, asyncio

load_dotenv('keys.env')
BOT_TOKEN = os.getenv('BOT_KEY')
# BACKEND_API_URL = "https://eyemanowar.pythonanywhere.com/api/latest-releases"

ASK_SERIES, ASK_MORE = range(2)

SUBSCRIBE = "🔔 Subscribe"
UNSUBSCRIBE = "🔕 Unsubscribe"

# The weekly digest goes out on Wednesdays at 10:00, Warsaw time.
DIGEST_WEEKDAY = 2  # Monday is 0
DIGEST_TIME = time(10, 0, tzinfo=ZoneInfo("Europe/Warsaw"))
DIGEST_RETRIES = 3
DIGEST_RETRY_DELAY = 60 * 60  # seconds

THIS_WEEK = "📅 This week"
NEXT_WEEK = "⏭ Next week"
OLD_RELEASES = "📅 Releases"  # still on the keyboards of people who haven't got the new menu yet

DETAILS_INTERVAL = 6 * 60 * 60  # seconds
DETAILS_PAUSE = 4  # seconds, which leaves some of Metron's 20 requests a minute for the buttons

logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

class Bot:

    def __init__(self):
        self.db = DbHandler()
        self.db.init_db()
        self.releases = Releases()
        self.digest_lock = asyncio.Lock()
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
📅 This week — this week's pull list as a Telegraph link
⏭ Next week — what's coming out next week
🔔 Subscribe — get the pull list every Wednesday at 10:00 (Warsaw time)
⚙️ Settings — manage your list and filters

SETTINGS
📋 List — show your reading list
➕ Add — add series (type one per line, or upload .json/.csv)
➖ Remove — remove series (type or upload)
⚙️ Filter mode — choose what your pull lists show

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

    @staticmethod
    def build_main_menu(subscribed):
        return ReplyKeyboardMarkup(
            [[THIS_WEEK, NEXT_WEEK], [UNSUBSCRIBE if subscribed else SUBSCRIBE, "⚙️ Settings"]],
            resize_keyboard=True,
            input_field_placeholder="Choose an action"
        )

    def main_menu(self, user_id):
        return self.build_main_menu(self.db.is_subscribed(user_id))

    async def on_error(self, update: Update, context: ContextTypes.DEFAULT_TYPE ):
        logger.error("Handler error", exc_info=context.error)
        if isinstance(update, Update) and update.effective_message:
            await update.effective_message.reply_text("Something went wrong. Try again.")

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        self.db.add_user(user.id, user.username)
        await update.message.reply_text(f"Hi {user.username}!")
        await update.message.reply_text(self.greeting_message)
        await update.message.reply_text("Choose an option:", reply_markup=self.main_menu(update.effective_user.id))

    async def list_series(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        reading_list = self.db.get_reading_list(user.id)
        if not reading_list:
            await update.message.reply_text(f"List is empty. Add series", reply_markup=self.main_menu(update.effective_user.id))
        else:
            series = "\n".join(f"• {x}".title() for x in reading_list)
            await update.message.reply_text(f'Your list is:\n{series}', reply_markup=self.main_menu(update.effective_user.id))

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
            await update.message.reply_text("Done!", reply_markup=self.main_menu(update.effective_user.id))
            return ConversationHandler.END

    async def cancel(self,update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text('Cancelled.', reply_markup=ReplyKeyboardRemove())
        return ConversationHandler.END

    async def show_this_week(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.show_releases(update, self.date.get_the_current_week(), use_backup=True)

    async def show_next_week(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.show_releases(update, self.date.get_the_next_week(), use_backup=False)

    async def show_releases(self, update, week, use_backup):
        user = update.effective_user
        await update.message.reply_text("Getting releases...")
        try:
            releases, source = await asyncio.to_thread(self.releases.fetch, week, use_backup)
        except RuntimeError as e:
            logger.error("fetch failed", exc_info=e)
            await update.message.reply_text("Couldn't reach the source. Try again later.")
            return

        sections = self.releases.select(releases, user.id)
        if not sections:
            await update.message.reply_text(self.empty_message(user.id, week))
            return

        links = await self.publish(week, sections, source)
        await update.message.reply_text(self.format_links(week, links))

    async def publish(self, week, sections, source):
        return await asyncio.to_thread(self.tg.publish, sections, f"Releases {self.week_name(week)}",
                                       credit_nodes(source))

    @staticmethod
    def week_name(week):
        start, end = (datetime.strptime(day, '%Y-%m-%d') for day in week)
        return f"{start:%b} {start.day} – {end:%b} {end.day}"

    def empty_message(self, user_id, week):
        """Say that nothing came out, and suggest a filter that shows more."""
        suggestion = {
            'list': "🆕 First Issues or ⭐ List + First",
            'first': "🌐 All Series",
            'list_and_first': "🌐 All Series",
        }.get(self.db.get_filter_mode(user_id))
        message = f"No releases for {self.week_name(week)} with your filter."
        if suggestion:
            message += f" To see more, try {suggestion} in ⚙️ Settings → ⚙️ Filter mode."
        return message

    @staticmethod
    def format_links(week, links):
        """Build the message with links to every page of the digest."""
        if not any(url for _, url in links):
            return "Couldn't publish the digest. Try again later."
        header = f"Your pull list for {Bot.week_name(week)}:"
        if len(links) == 1:
            return f"{header}\n{links[0][1]}"
        lines = [f"{number}. {label}: {url or 'could not be published, try again later'}"
                 for number, (label, url) in enumerate(links, start=1)]
        return "\n".join([header, *lines])

    @staticmethod
    def now():
        return datetime.now(DIGEST_TIME.tzinfo)

    def digest_is_due(self):
        """True from Wednesday 10:00 until the end of the week."""
        now = self.now()
        return (now.weekday(), now.time()) >= (DIGEST_WEEKDAY, DIGEST_TIME.replace(tzinfo=None))

    async def subscribe(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        self.db.add_user(user.id, user.username)
        self.db.set_subscribed(user.id, True)
        first = "this Wednesday"
        if self.digest_is_due():
            # This week's digest has already gone out, so start with the next one.
            self.db.mark_digest_sent(user.id, self.date.get_the_current_week()[0])
            first = "next Wednesday"
        await update.message.reply_text(
            f"Subscribed! You'll get your pull list every Wednesday at 10:00 (Warsaw time), starting {first}.",
            reply_markup=self.main_menu(user.id))

    async def unsubscribe(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        self.db.set_subscribed(user.id, False)
        await update.message.reply_text("Unsubscribed. You can still tap 📅 This week at any time.",
                                        reply_markup=self.main_menu(user.id))

    async def send_digests(self, context: ContextTypes.DEFAULT_TYPE):
        """Send this week's digest to every subscriber who hasn't had it yet.

        Runs on schedule and at startup, and again later if anything failed.
        """
        async with self.digest_lock:  # two runs at once could send the same digest twice
            if not self.digest_is_due():
                return
            week = self.date.get_the_current_week()
            subscribers = self.db.get_pending_subscribers(week[0])
            if not subscribers:
                return

            retries = context.job.data or 0
            last_try = retries >= DIGEST_RETRIES
            try:
                # Comic Vine misses many releases early in the week, so it's only used as a last resort.
                releases, source = await asyncio.to_thread(self.releases.fetch, week, last_try)
            except RuntimeError as e:
                logger.error("Digest: fetching releases failed", exc_info=e)
                failed = len(subscribers)
            else:
                failed = 0
                for user_id in subscribers:
                    if not await self.send_digest(context.bot, user_id, week, releases, source):
                        failed += 1

            if failed and not last_try:
                context.job_queue.run_once(self.send_digests, DIGEST_RETRY_DELAY, data=retries + 1)

    async def send_digest(self, telegram_bot, user_id, week, releases, source):
        """Send one user's digest. Returns False if it should be tried again later."""
        try:
            sections = self.releases.select(releases, user_id)
            if sections:
                links = await self.publish(week, sections, source)
                if not any(url for _, url in links):
                    return False
                text = self.format_links(week, links)
            else:
                text = self.empty_message(user_id, week)
            await telegram_bot.send_message(user_id, text)
        except Forbidden:
            logger.warning("Digest: a user blocked the bot, unsubscribing them")
            self.db.set_subscribed(user_id, False)
            return True
        except Exception as e:  # one user's problem must not stop the others
            logger.error("Digest: sending to one user failed", exc_info=e)
            return False
        self.db.mark_digest_sent(user_id, week[0])
        return True

    async def load_details(self, context: ContextTypes.DEFAULT_TYPE):
        """Save descriptions and links for this week and next week, slowly enough for Metron's limit."""
        failures = 0
        for week in (self.date.get_the_current_week(), self.date.get_the_next_week()):
            try:
                releases = await asyncio.to_thread(self.releases.without_details, week)
            except RuntimeError as e:
                logger.error("Loading the release list failed", exc_info=e)
                continue
            for release in releases:
                try:
                    await asyncio.to_thread(self.releases.load_details, release)
                    failures = 0
                    await asyncio.sleep(DETAILS_PAUSE)
                except RuntimeError as e:
                    logger.error("Loading release details failed", exc_info=e)
                    failures += 1
                    if failures == 3:
                        return  # Metron is probably down; the next run continues from here
                    await asyncio.sleep(60)

    async def on_startup(self, context: ContextTypes.DEFAULT_TYPE):
        """Load descriptions first, so a digest missed while the bot was off includes them."""
        await self.load_details(context)
        await self.send_digests(context)

    async def open_settings(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text("Choose settings:", reply_markup=self.settings_menu)

    async def back_to_main(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text("Back on main menu", reply_markup=self.main_menu(update.effective_user.id))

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
        (MessageHandler, filters.Text([THIS_WEEK, OLD_RELEASES]), bot.show_this_week),
        (MessageHandler, filters.Text([NEXT_WEEK]), bot.show_next_week),
        (MessageHandler, filters.Text([SUBSCRIBE]), bot.subscribe),
        (MessageHandler, filters.Text([UNSUBSCRIBE]), bot.unsubscribe),
        (MessageHandler, filters.Text(["⚙️ Settings"]), bot.open_settings),
        (MessageHandler, filters.Text(["⬅ Back"]), bot.back_to_main),
        (MessageHandler, filters.Text(["⬅ Back To Settings"]), bot.back_to_settings),
        (MessageHandler, filters.Text(["⚙️ Filter mode"]), bot.filter_settings),
        (MessageHandler, filters.Text(["📖 Reading List", "🌐 All Series", "🆕 First Issues", "⭐ List + First"]), bot.set_mode),
        (MessageHandler, filters.Text(["📋 List"]), bot.list_series),
    ]
    menu_buttons = filters.Text([
        button.text
        for menu in (bot.build_main_menu(True), bot.build_main_menu(False), bot.settings_menu, bot.filter_menu)
        for row in menu.keyboard
        for button in row
    ] + [OLD_RELEASES])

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

    # The scheduler counts days from Sunday, Python counts from Monday.
    # misfire_grace_time=None: run late rather than skip, for example after the computer slept.
    application.job_queue.run_daily(bot.send_digests, DIGEST_TIME, days=((DIGEST_WEEKDAY + 1) % 7,),
                                    job_kwargs={'misfire_grace_time': None})
    application.job_queue.run_repeating(bot.load_details, DETAILS_INTERVAL)
    application.job_queue.run_once(bot.on_startup, 5)
    return application


def main() -> None:
    """Start the bot."""
    build_application(Bot(), BOT_TOKEN).run_polling()


if __name__ == "__main__":
    main()
