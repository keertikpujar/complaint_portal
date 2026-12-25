# Gunicorn automatically loads this file when running `gunicorn app:app`.
# Raise the HTTP request line limit from Gunicorn's 4094-byte default to the
# maximum safe value (8190 bytes) so moderately long query strings (such as a
# 5000-character tracking ID on /track?ref=...) reach Flask and show the
# portal's own error page instead of Gunicorn's bare 414 HTML page.
limit_request_line = 8190
