"""
Email service using Brevo (Sendinblue) API.
"""

import httpx
from app.core.config import settings

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"


class EmailService:
    def __init__(self):
        self.api_key = settings.BREVO_API_KEY
        self.sender = {
            "name": settings.EMAIL_SENDER_NAME,
            "email": settings.EMAIL_SENDER_ADDRESS
        }

    async def send_invitation(self, vendor_name: str, vendor_email: str, token: str):
        """Send an invitation email to a new vendor."""
        # In a real app, this would be a full HTML template
        # For now, we'll provide the activation link
        activation_link = f"http://127.0.0.1:8000/admin/vendors/activate?token={token}"
        
        html_content = f"""
        <div style="font-family: sans-serif; max-width: 600px; margin: 0 auto; padding: 20px; border: 1px solid #e5e7eb; border-radius: 12px;">
          <h2 style="color: #111827;">Welcome to Bro Dewata, {vendor_name}!</h2>
          <p style="color: #4b5563; line-height: 1.6;">You have been invited to join our curated tourism marketplace. To get started and set up your profile, please activate your account using the button below.</p>
          <div style="margin: 30px 0;">
            <a href="{activation_link}" 
               style="background-color: #111827; color: #ffffff; padding: 12px 24px; border-radius: 9999px; text-decoration: none; font-weight: bold; font-size: 14px;">
              Activate Account
            </a>
          </div>
          <p style="color: #9ca3af; font-size: 12px;">This link will expire in 48 hours. If you did not expect this invitation, you can safely ignore this email.</p>
        </div>
        """

        payload = {
            "sender": self.sender,
            "to": [{"email": vendor_email, "name": vendor_name}],
            "subject": f"Invitation: Join Bro Dewata — {vendor_name}",
            "htmlContent": html_content
        }

        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(
                    BREVO_API_URL,
                    json=payload,
                    headers={
                        "api-key": self.api_key,
                        "content-type": "application/json",
                        "accept": "application/json"
                    },
                    timeout=10.0
                )
                response.raise_for_status()
                return True
            except Exception as e:
                print(f"Error sending email via Brevo: {e}")
                return False


email_service = EmailService()
