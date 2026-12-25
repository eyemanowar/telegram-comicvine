import re
from datetime import datetime, timedelta
import urllib
import json
import requests
import logging
from releases import Releases
from telegraph import Telegraph
from time_helper import Date

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)

releases = Releases()
tg = Telegraph()
date = Date()

today = date.get_the_current_week()
print(today)
this_week, _ = releases.fetch(today, use_backup=True)
print(tg.publish(releases.select(this_week, 1)))
