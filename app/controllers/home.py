from fastapi import APIRouter, Form, HTTPException
from fastapi.responses import HTMLResponse
from app.services.email_service import EmailService
from app.schemas.deletion_request import DeletionRequestForm
from typing import Optional
from datetime import datetime
import logging

logger = logging.getLogger(__name__)
router = APIRouter()
email_service = EmailService()

@router.get("/", response_class=HTMLResponse)
async def root():
    """
    Root endpoint with basic API information and link to account deletion
    """
    html_content = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Frugify AI - API</title>
    <style>
      body {
        font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        margin: 0;
        padding: 20px;
        min-height: 100vh;
        display: flex;
        align-items: center;
        justify-content: center;
      }
      .container {
        max-width: 600px;
        background: #fff;
        padding: 40px;
        border-radius: 16px;
        box-shadow: 0 10px 30px rgba(0,0,0,0.15);
        text-align: center;
      }
      h1 {
        color: #2c3e50;
        font-size: 36px;
        margin-bottom: 20px;
      }
      p {
        color: #555;
        font-size: 18px;
        line-height: 1.6;
        margin-bottom: 30px;
      }
      .buttons {
        display: flex;
        gap: 20px;
        justify-content: center;
        flex-wrap: wrap;
      }
      .btn {
        padding: 12px 24px;
        border-radius: 50px;
        text-decoration: none;
        font-weight: 600;
        transition: transform 0.2s ease;
      }
      .btn:hover {
        transform: translateY(-2px);
      }
      .btn-primary {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
      }
      .btn-secondary {
        background: #f8f9fa;
        color: #495057;
        border: 2px solid #dee2e6;
      }
      .emoji {
        font-size: 48px;
        margin-bottom: 20px;
      }
    </style>
    </head>
    <body>
    <div class="container">
      <div class="emoji">🤖💰</div>
      <h1>Frugify AI</h1>
      <p>Your intelligent financial assistant API is running successfully!</p>
      <div class="buttons">
        <a href="/docs" class="btn btn-primary">📚 API Documentation</a>
        <a href="/delete-account" class="btn btn-secondary">🗑️ Delete Account</a>
      </div>
    </div>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content, status_code=200)

@router.get("/delete-account", response_class=HTMLResponse)
async def delete_account_page():
    """
    Publicly accessible home page with account deletion request form
    """
    html_content = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Request Account & Data Deletion - Frugify AI</title>
    <style>
      body {
        font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, sans-serif;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        margin: 0;
        padding: 20px;
        color: #333;
        min-height: 100vh;
      }
      .container {
        max-width: 700px;
        background: #fff;
        padding: 40px;
        margin: 40px auto;
        box-shadow: 0 10px 30px rgba(0,0,0,0.15);
        border-radius: 16px;
        position: relative;
        overflow: hidden;
      }
      .container::before {
        content: '';
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        height: 4px;
        background: linear-gradient(90deg, #667eea, #764ba2);
      }
      h1 {
        font-size: 32px;
        color: #2c3e50;
        margin-bottom: 10px;
        font-weight: 700;
        text-align: center;
      }
      .subtitle {
        text-align: center;
        color: #7f8c8d;
        font-size: 16px;
        margin-bottom: 30px;
      }
      p {
        font-size: 16px;
        line-height: 1.6;
        color: #555;
        margin-bottom: 20px;
      }
      .info-box {
        background: #f8f9fa;
        border-left: 4px solid #667eea;
        padding: 20px;
        margin: 25px 0;
        border-radius: 0 8px 8px 0;
      }
      .info-box p {
        margin: 0;
        color: #2c3e50;
      }
      form {
        margin-top: 30px;
      }
      label {
        display: block;
        font-weight: 600;
        margin-bottom: 8px;
        color: #2c3e50;
        font-size: 14px;
      }
      input, textarea {
        width: 100%;
        padding: 12px 16px;
        margin: 8px 0 20px 0;
        border: 2px solid #e9ecef;
        border-radius: 8px;
        font-size: 16px;
        transition: border-color 0.3s ease, box-shadow 0.3s ease;
        box-sizing: border-box;
      }
      input:focus, textarea:focus {
        outline: none;
        border-color: #667eea;
        box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.1);
      }
      textarea {
        resize: vertical;
        min-height: 100px;
      }
      .button-container {
        text-align: center;
        margin-top: 30px;
      }
      button {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: #fff;
        padding: 14px 32px;
        border: none;
        font-size: 16px;
        font-weight: 600;
        border-radius: 50px;
        cursor: pointer;
        transition: transform 0.2s ease, box-shadow 0.2s ease;
        min-width: 200px;
      }
      button:hover {
        transform: translateY(-2px);
        box-shadow: 0 8px 25px rgba(102, 126, 234, 0.3);
      }
      button:active {
        transform: translateY(0);
      }
      .footer {
        margin-top: 40px;
        padding-top: 20px;
        border-top: 1px solid #e9ecef;
        text-align: center;
        font-size: 14px;
        color: #6c757d;
      }
      .footer strong {
        color: #495057;
      }
      .warning {
        background: #fff3cd;
        border: 1px solid #ffeaa7;
        border-radius: 8px;
        padding: 15px;
        margin: 20px 0;
        color: #856404;
      }
      .warning strong {
        color: #664d03;
      }
      @media (max-width: 768px) {
        .container {
          margin: 20px;
          padding: 30px 20px;
        }
        h1 {
          font-size: 28px;
        }
        button {
          width: 100%;
        }
      }
    </style>
    </head>
    <body>
    <div class="container">
      <h1>🗑️ Request Account & Data Deletion</h1>
      <p class="subtitle">Frugify AI - Your Financial Assistant</p>

      <p>
        If you wish to delete your account and all associated personal data from <strong>Frugify AI</strong>, please fill out the form below.  
      </p>

      <div class="info-box">
        <p>
          <strong>What will be deleted:</strong> Profile information, transaction history, AI chat logs, usage analytics, and other personal records associated with your account.
        </p>
      </div>

      <div class="warning">
        <p>
          <strong>⚠️ Important Notice:</strong> Some information (such as transaction records or legal documentation) may be retained as required by law for up to 6 months. This deletion action cannot be undone.
        </p>
      </div>

      <p>
        After you submit this request, our support team will confirm the deletion via email within <strong>7 business days</strong>. You will receive a confirmation once your data has been permanently removed from our systems.
      </p>

      <form action="/submit-deletion-request" method="post")>
        <label for="name">Full Name *</label>
        <input type="text" name="name" id="name" placeholder="Enter your full name" required>

        <label for="email">Email Address (used in app) *</label>
        <input type="email" name="email" id="email" placeholder="Enter your registered email" required>

        <label for="username">App Username (if applicable)</label>
        <input type="text" name="username" id="username" placeholder="Enter your username (optional)">

        <label for="reason">Reason for deletion (optional)</label>
        <textarea name="reason" id="reason" rows="3" placeholder="Help us improve by sharing why you're leaving (optional)"></textarea>

        <label for="message">Additional Notes (optional)</label>
        <textarea name="message" id="message" rows="4" placeholder="Any additional information or special requests"></textarea>

        <div class="button-container">
          <button type="submit">🚀 Submit Deletion Request</button>
        </div>
      </form>

      <div class="footer">
        <p>
          <strong>Developer:</strong> Frugify AI Team<br>
          <strong>Support:</strong> support@frugifyai.com<br>
          <strong>Privacy Policy:</strong> We take your privacy seriously and comply with all applicable data protection regulations.
        </p>
      </div>
    </div>
    </body>
    </html>
    """
    
    return HTMLResponse(content=html_content, status_code=200)

@router.get("/health", response_class=HTMLResponse)
async def health_check():
    """
    Simple health check endpoint
    """
    return HTMLResponse(content="<h1>Frugify AI API is running! 🚀</h1><p>Visit <a href='/'>home page</a> or <a href='/delete-account'>account deletion page</a>.</p>", status_code=200)

@router.post("/submit-deletion-request", response_class=HTMLResponse)
async def submit_deletion_request(
    name: str = Form(...),
    email: str = Form(...),
    username: Optional[str] = Form(None),
    reason: Optional[str] = Form(None),
    message: Optional[str] = Form(None)
):
    """
    Handle deletion request form submission
    """
    try:
        # Validate form data
        form_data = DeletionRequestForm(
            name=name,
            email=email,
            username=username,
            reason=reason,
            message=message
        )
        
        # Add submission timestamp
        submission_data = form_data.dict()
        submission_data['submitted_at'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S UTC")
        
        # Send email to support team
        support_email_sent = await email_service.send_deletion_request_email(submission_data)
        
        # Send confirmation email to user
        confirmation_email_sent = await email_service.send_confirmation_email(
            form_data.email, 
            form_data.name
        )
        
        if support_email_sent and confirmation_email_sent:
            return HTMLResponse(content=_get_success_page(form_data.name), status_code=200)
        else:
            return HTMLResponse(content=_get_error_page("Email delivery failed"), status_code=500)
            
    except Exception as e:
        logger.error(f"Error processing deletion request: {str(e)}")
        return HTMLResponse(content=_get_error_page(str(e)), status_code=400)

def _get_success_page(user_name: str) -> str:
    """Generate success page HTML"""
    return f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Request Submitted - Frugify AI</title>
    <style>
      body {{

        font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, sans-serif;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        margin: 0;
        padding: 20px;
        color: #333;
        min-height: 100vh;
      }}
      .container {{
        max-width: 600px;
        background: #fff;
        padding: 40px;
        margin: 40px auto;
        box-shadow: 0 10px 30px rgba(0,0,0,0.15);
        border-radius: 16px;
        text-align: center;
      }}
      .success-icon {{
        font-size: 64px;
        margin-bottom: 20px;
      }}
      h1 {{
        font-size: 28px;
        color: #27ae60;
        margin-bottom: 20px;
      }}
      p {{
        font-size: 16px;
        line-height: 1.6;
        color: #555;
        margin-bottom: 20px;
      }}
      .info-box {{
        background: #d4edda;
        border: 1px solid #c3e6cb;
        padding: 20px;
        margin: 25px 0;
        border-radius: 8px;
      }}
      .button {{
        display: inline-block;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: #fff;
        padding: 12px 24px;
        text-decoration: none;
        border-radius: 50px;
        font-weight: 600;
        margin-top: 20px;
        transition: transform 0.2s ease;
      }}
      .button:hover {{
        transform: translateY(-2px);
      }}
    </style>
    </head>
    <body>
    <div class="container">
      <div class="success-icon">✅</div>
      <h1>Request Submitted Successfully!</h1>
      
      <p>Thank you, <strong>{user_name}</strong>! Your account deletion request has been submitted successfully.</p>
      
      <div class="info-box">
        <p><strong>What happens next:</strong></p>
        <ul style="text-align: left; margin: 10px 0;">
          <li>You will receive a confirmation email shortly</li>
          <li>Our support team will review your request</li>
          <li>Your account will be deleted within 7 business days</li>
          <li>A final confirmation will be sent once completed</li>
        </ul>
      </div>
      
      <p>If you have any questions, please contact us at <strong>frugify.in@gmail.com</strong></p>
      
      <a href="/" class="button">← Back to Home</a>
    </div>
    </body>
    </html>
    """

def _get_error_page(error_message: str) -> str:
    """Generate error page HTML"""
    return f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Error - Frugify AI</title>
    <style>
      body {{
        font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, sans-serif;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        margin: 0;
        padding: 20px;
        color: #333;
        min-height: 100vh;
      }}
      .container {{
        max-width: 600px;
        background: #fff;
        padding: 40px;
        margin: 40px auto;
        box-shadow: 0 10px 30px rgba(0,0,0,0.15);
        border-radius: 16px;
        text-align: center;
      }}
      .error-icon {{
        font-size: 64px;
        margin-bottom: 20px;
      }}
      h1 {{
        font-size: 28px;
        color: #e74c3c;
        margin-bottom: 20px;
      }}
      p {{
        font-size: 16px;
        line-height: 1.6;
        color: #555;
        margin-bottom: 20px;
      }}
      .error-box {{
        background: #f8d7da;
        border: 1px solid #f5c6cb;
        padding: 20px;
        margin: 25px 0;
        border-radius: 8px;
        color: #721c24;
      }}
      .button {{
        display: inline-block;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: #fff;
        padding: 12px 24px;
        text-decoration: none;
        border-radius: 50px;
        font-weight: 600;
        margin-top: 20px;
        transition: transform 0.2s ease;
      }}
      .button:hover {{
        transform: translateY(-2px);
      }}
    </style>
    </head>
    <body>
    <div class="container">
      <div class="error-icon">❌</div>
      <h1>Oops! Something went wrong</h1>
      
      <p>We encountered an error while processing your deletion request.</p>
      
      <div class="error-box">
        <p><strong>Error:</strong> {error_message}</p>
      </div>
      
      <p>Please try again, or contact our support team at <strong>frugify.in@gmail.com</strong> if the problem persists.</p>
      
      <a href="/" class="button">← Try Again</a>
    </div>
    </body>
    </html>
    """
