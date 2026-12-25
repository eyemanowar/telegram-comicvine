from datetime import datetime, timedelta

class Date:
        
    def get_current_date(self):
        return datetime.today()

    def get_the_next_week(self):
        start = self.get_current_date() + timedelta(days=(7 - self.get_current_date().weekday()))
        end = start + timedelta(days=6)
        start_str = start.strftime('%Y-%m-%d')
        end_str = end.strftime('%Y-%m-%d')
        return (start_str, end_str)

    def get_the_current_week(self):
        start = self.get_current_date() + timedelta(days=(0 - self.get_current_date().weekday()))
        end = start + timedelta(days=6)
        start_str = start.strftime('%Y-%m-%d')
        end_str = end.strftime('%Y-%m-%d')
        return (start_str, end_str)