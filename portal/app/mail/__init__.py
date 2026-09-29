"""Portal account email: activation/confirmation/reset links and security
notices to employees - never simulations (GoPhish sends those). The
portal's OWN copy of the backend's app/mail (decision E): its own SMTP
settings (PORTAL_SMTP_*) and dev outbox.

mailer.py delivers (SMTP from the settings, or the dev outbox), outbox.py is
the dev outbox, templates.py writes the messages.
"""
