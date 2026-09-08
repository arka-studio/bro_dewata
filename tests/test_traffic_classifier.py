from app.core.traffic_classifier import classify_user_agent


def test_googlebot():
    assert classify_user_agent("Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)") == "GOOGLEBOT"


def test_bingbot():
    assert classify_user_agent("Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)") == "BINGBOT"


def test_ai_crawler():
    assert classify_user_agent("Mozilla/5.0 GPTBot/1.2") == "AI_CRAWLER"


def test_seo_bot():
    assert classify_user_agent("Mozilla/5.0 (compatible; AhrefsBot/7.0)") == "SEO_BOT"


def test_applebot():
    assert classify_user_agent("Mozilla/5.0 Applebot/0.1") == "APPLEBOT"


def test_applebot_extended_remains_ai_crawler():
    assert classify_user_agent("Mozilla/5.0 Applebot-Extended/1.0") == "AI_CRAWLER"


def test_generic_bot():
    assert classify_user_agent("Mozilla/5.0 compatible; ExampleBot/1.0") == "OTHER_BOT"


def test_normal_browser():
    assert classify_user_agent("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140.0 Safari/537.36") == "HUMAN"


def test_missing_user_agent():
    assert classify_user_agent(None) == "UNKNOWN"
