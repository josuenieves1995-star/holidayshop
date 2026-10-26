from logger import Logger

_penny = Logger("penny_trades.csv", "penny_agent.log")
log_trade = _penny.log_trade
log_event = _penny.log_event
