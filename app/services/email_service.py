import aiosmtplib
import os
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Dict, Any
import logging

logger = logging.getLogger(__name__)

class EmailService:
    def __init__(self):
        self.smtp_host = os.getenv('SMTP_HOST', 'smtp.gmail.com')
        self.smtp_port = int(os.getenv('SMTP_PORT', '587'))
        self.smtp_user = os.getenv('SMTP_USER')
        self.smtp_pass = os.getenv('SMTP_PASS')
        self.smtp_tls = os.getenv('SMTP_TLS', 'true').lower() == 'true'
        self.from_email = os.getenv('FROM_EMAIL', self.smtp_user)
        self.from_name = os.getenv('FROM_NAME', 'Frugify AI Support')
        self.support_email = os.getenv('SUPPORT_EMAIL', self.smtp_user)

    async def send_deletion_request_email(self, form_data: Dict[str, Any]) -> bool:
        """
        Send account deletion request email to support team
        """
        try:
            # Create message
            message = MIMEMultipart()
            message["From"] = f"{self.from_name} <{self.from_email}>"
            message["To"] = self.support_email
            message["Subject"] = f"🗑️ Account Deletion Request - {form_data.get('name', 'Unknown User')}"

            # Create email body
            body = self._create_deletion_request_body(form_data)
            message.attach(MIMEText(body, "html"))

            # Send email
            await aiosmtplib.send(
                message,
                hostname=self.smtp_host,
                port=self.smtp_port,
                start_tls=self.smtp_tls,
                username=self.smtp_user,
                password=self.smtp_pass,
            )

            logger.info(f"Deletion request email sent successfully for user: {form_data.get('email')}")
            return True

        except Exception as e:
            logger.error(f"Failed to send deletion request email: {str(e)}")
            return False

    async def send_confirmation_email(self, user_email: str, user_name: str) -> bool:
        """
        Send confirmation email to the user who requested account deletion
        """
        try:
            # Create message
            message = MIMEMultipart()
            message["From"] = f"{self.from_name} <{self.from_email}>"
            message["To"] = user_email
            message["Subject"] = "✅ Account Deletion Request Received - Frugify AI"

            # Create email body
            body = self._create_confirmation_body(user_name)
            message.attach(MIMEText(body, "html"))

            # Send email
            await aiosmtplib.send(
                message,
                hostname=self.smtp_host,
                port=self.smtp_port,
                start_tls=self.smtp_tls,
                username=self.smtp_user,
                password=self.smtp_pass,
            )

            logger.info(f"Confirmation email sent successfully to: {user_email}")
            return True

        except Exception as e:
            logger.error(f"Failed to send confirmation email: {str(e)}")
            return False

    def _create_deletion_request_body(self, form_data: Dict[str, Any]) -> str:
        """Create HTML body for deletion request email"""
        return f"""
        <!DOCTYPE html>
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 20px; border-radius: 8px 8px 0 0; }}
                .content {{ background: #f9f9f9; padding: 20px; border-radius: 0 0 8px 8px; }}
                .field {{ margin-bottom: 15px; }}
                .label {{ font-weight: bold; color: #555; }}
                .value {{ background: white; padding: 10px; border-radius: 4px; margin-top: 5px; }}
                .warning {{ background: #fff3cd; border: 1px solid #ffeaa7; padding: 15px; border-radius: 4px; margin: 20px 0; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h2>🗑️ Account Deletion Request</h2>
                    <p>A user has requested to delete their account and data from Frugify AI</p>
                </div>
                <div class="content">
                    <div class="field">
                        <div class="label">Full Name:</div>
                        <div class="value">{form_data.get('name', 'Not provided')}</div>
                    </div>
                    <div class="field">
                        <div class="label">Email Address:</div>
                        <div class="value">{form_data.get('email', 'Not provided')}</div>
                    </div>
                    <div class="field">
                        <div class="label">Username:</div>
                        <div class="value">{form_data.get('username', 'Not provided')}</div>
                    </div>
                    <div class="field">
                        <div class="label">Reason for Deletion:</div>
                        <div class="value">{form_data.get('reason', 'Not provided')}</div>
                    </div>
                    <div class="field">
                        <div class="label">Additional Notes:</div>
                        <div class="value">{form_data.get('message', 'Not provided')}</div>
                    </div>
                    
                    <div class="warning">
                        <strong>⚠️ Action Required:</strong>
                        <ul>
                            <li>Verify the user's identity</li>
                            <li>Process account deletion within 7 business days</li>
                            <li>Send confirmation email once completed</li>
                            <li>Retain legally required data as per policy</li>
                        </ul>
                    </div>
                    
                    <p><strong>Submitted on:</strong> {form_data.get('submitted_at', 'Unknown')}</p>
                </div>
            </div>
        </body>
        </html>
        """

    def _create_confirmation_body(self, user_name: str) -> str:
        """Create HTML body for confirmation email"""
        return f"""
        <!DOCTYPE html>
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 20px; border-radius: 8px 8px 0 0; }}
                .content {{ background: #f9f9f9; padding: 20px; border-radius: 0 0 8px 8px; }}
                .info-box {{ background: #d4edda; border: 1px solid #c3e6cb; padding: 15px; border-radius: 4px; margin: 20px 0; }}
                .warning {{ background: #fff3cd; border: 1px solid #ffeaa7; padding: 15px; border-radius: 4px; margin: 20px 0; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h2>✅ Account Deletion Request Received</h2>
                    <p>Thank you for using Frugify AI</p>
                </div>
                <div class="content">
                    <p>Dear {user_name or 'User'},</p>
                    
                    <p>We have received your request to delete your account and associated data from Frugify AI.</p>
                    
                    <div class="info-box">
                        <strong>✅ What happens next:</strong>
                        <ul>
                            <li>Our support team will review your request</li>
                            <li>We will verify your identity for security purposes</li>
                            <li>Your account and data will be deleted within 7 business days</li>
                            <li>You will receive a final confirmation email once completed</li>
                        </ul>
                    </div>
                    
                    <div class="warning">
                        <strong>⚠️ Important:</strong>
                        <p>This action cannot be undone. Some data may be retained for legal compliance purposes for up to 6 months.</p>
                    </div>
                    
                    <p>If you have any questions or need assistance, please contact our support team at <strong>{self.support_email}</strong>.</p>
                    
                    <p>Thank you for being part of the Frugify AI community.</p>
                    
                    <p>Best regards,<br>
                    The Frugify AI Team</p>
                </div>
            </div>
        </body>
        </html>
        """
