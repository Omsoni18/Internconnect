"""SMS backend for the end-to-end test harness ONLY.

Lets the browser test run the API with production settings (DEBUG=False), where the
development console backend refuses to load. It still receives the real, randomly
generated OTP from the API (which stores only its hash); it just writes the message to
a file the test can read instead of calling Twilio/MSG91. Never configure this in a
deployment - it is not on the API's import path unless the test adds it.
"""
import os

from accounts.sms import BaseSMSBackend


class FileSMSBackend(BaseSMSBackend):
    def send_otp(self, phone, code):
        with open(os.environ["E2E_SMS_FILE"], "a") as fh:
            fh.write(f"[DEV SMS] to {phone}: {code}\n")
