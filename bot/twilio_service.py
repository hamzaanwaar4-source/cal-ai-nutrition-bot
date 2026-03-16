import os
import logging
from twilio.rest import Client
from django.conf import settings

logger = logging.getLogger(__name__)

# Initialize Twilio client
account_sid = os.getenv('TWILIO_ACCOUNT_SID')
auth_token = os.getenv('TWILIO_AUTH_TOKEN')
twilio_number = os.getenv('TWILIO_WHATSAPP_NUMBER', 'whatsapp:+14155238886')

client = Client(account_sid, auth_token)


def send_whatsapp_message(to_number, message):
    """
    Send WhatsApp message via Twilio
    
    Args:
        to_number: Recipient WhatsApp number (with 'whatsapp:' prefix)
        message: Message text to send
    
    Returns:
        dict with status and message SID
    """
    try:
        # Clean up the number - remove spaces and ensure proper format
        to_number = to_number.strip().replace(' ', '')
        
        # Ensure number has whatsapp: prefix
        if not to_number.startswith('whatsapp:'):
            to_number = f'whatsapp:{to_number}'
        
        sent_message = client.messages.create(
            from_=twilio_number,
            to=to_number,
            body=message
        )
        
        return {
            'status': 'success',
            'sid': sent_message.sid,
            'message': 'Message sent successfully'
        }
    
    except Exception as e:
        # Log error without exposing the recipient phone number
        logger.error(f"Error sending WhatsApp message: {type(e).__name__}")
        return {
            'status': 'error',
            'message': str(e)
        }


def download_media(media_url):
    """
    Download media file from Twilio using authenticated request
    
    Args:
        media_url: URL of the media file from Twilio
    
    Returns:
        bytes or None
    """
    import requests
    from requests.auth import HTTPBasicAuth
    
    try:
        response = requests.get(
            media_url,
            auth=HTTPBasicAuth(account_sid, auth_token),
            timeout=30
        )
        
        if response.status_code == 200:
            return response.content
        else:
            logger.warning(f"Failed to download media: HTTP {response.status_code}")
            return None
    
    except Exception as e:
        logger.error(f"Error downloading media: {type(e).__name__}")
        return None


def get_media_url_as_data_uri(media_url, media_type='image/jpeg'):
    """
    Convert Twilio media URL to data URI for OpenAI Vision
    
    Args:
        media_url: URL of the media file
        media_type: MIME type of the media
    
    Returns:
        data URI string or original URL
    """
    import base64
    
    try:
        # For OpenAI Vision, we can use the URL directly if it's publicly accessible
        # But Twilio media URLs require authentication, so we'll download and encode
        
        media_data = download_media(media_url)
        if media_data:
            encoded = base64.b64encode(media_data).decode('utf-8')
            return f"data:{media_type};base64,{encoded}"
        else:
            # Fallback: return original URL (may not work with OpenAI)
            return media_url
    
    except Exception as e:
        logger.error(f"Error converting media to data URI: {type(e).__name__}")
        return media_url
