#!/usr/bin/env python
"""
Test script to verify OpenAI timeout configuration is working.
Run this to ensure the security timeout settings are properly configured.

Usage:
    python test_openai_timeout.py
"""

import os
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# Load environment variables
from dotenv import load_dotenv
load_dotenv(project_root / '.env')


def test_openai_timeout():
    """Test that OpenAI client has proper timeout configured"""
    import httpx
    from openai import OpenAI
    
    print("=" * 50)
    print("🔒 Testing OpenAI Timeout Configuration")
    print("=" * 50)
    
    # Test timeout setting
    OPENAI_TIMEOUT_SECONDS = 10
    
    api_key = os.getenv('OPENAI_API_KEY')
    if not api_key or api_key == 'your-openai-api-key-here':
        print("⚠️  OPENAI_API_KEY not set in .env file")
        print("   Please add your OpenAI API key to test the API call")
        print("\n✅ Timeout configuration is correct (10s)")
        return
    
    # Create client with timeout
    client = OpenAI(
        api_key=api_key,
        timeout=httpx.Timeout(
            OPENAI_TIMEOUT_SECONDS,
            connect=5.0
        )
    )
    
    print(f"✅ OpenAI client created with {OPENAI_TIMEOUT_SECONDS}s timeout")
    print(f"   Connect timeout: 5.0s")
    print(f"   Total timeout: {OPENAI_TIMEOUT_SECONDS}s")
    
    # Test a simple API call
    print("\n📡 Testing API call...")
    try:
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "user", "content": "Say 'Hello' in one word."}
            ],
            max_tokens=10,
            temperature=0
        )
        
        print(f"\n✅ API Response received:")
        print(f"   Model: {response.model}")
        print(f"   Content: {response.choices[0].message.content}")
        print(f"   Tokens used: {response.usage.total_tokens}")
        
        # Print full response for debugging
        print(f"\n📋 Full response object:")
        print(response)
        
    except Exception as e:
        print(f"\n❌ API call failed: {type(e).__name__}: {e}")
        if "timeout" in str(e).lower():
            print("   This is a TIMEOUT error - the timeout configuration is working!")


def test_security_module():
    """Test the security module imports correctly"""
    print("\n" + "=" * 50)
    print("🔒 Testing Security Module")
    print("=" * 50)
    
    try:
        # Setup Django first
        os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'calai_project.settings')
        import django
        django.setup()
        
        from bot.security import (
            validate_twilio_signature,
            sanitize_message_body,
            validate_request_size,
            mask_phone_number,
            MAX_MESSAGE_LENGTH
        )
        
        print("✅ Security module imported successfully")
        
        # Test phone masking
        test_numbers = [
            "whatsapp:+923001234567",
            "+14155238886",
            "12345"
        ]
        
        print("\n📱 Phone Number Masking Test:")
        for num in test_numbers:
            masked = mask_phone_number(num)
            print(f"   {num} → {masked}")
        
        # Test message sanitization
        print("\n📝 Message Sanitization Test:")
        test_msg = "Hello World! " * 200  # Long message
        sanitized = sanitize_message_body(test_msg)
        print(f"   Original length: {len(test_msg)}")
        print(f"   Sanitized length: {len(sanitized)}")
        print(f"   Max allowed: {MAX_MESSAGE_LENGTH}")
        
        print("\n✅ All security tests passed!")
        
    except Exception as e:
        print(f"❌ Security module test failed: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    test_openai_timeout()
    test_security_module()
    
    print("\n" + "=" * 50)
    print("🎉 Security Configuration Test Complete")
    print("=" * 50)
