"""Account email: setup/invite/reset links and security notices to
PhishAwareness's own users - never simulations (GoPhish sends those).

mailer.py delivers (SMTP from the settings, or the dev outbox), outbox.py is
the dev outbox, templates.py writes the messages.
"""
