"""
M-Pesa adapter. Uses a STUB when MPESA_ENV=stub, otherwise calls Safaricom.

Real integration notes (Safaricom Daraja):
  - STK Push:  POST /mpesa/stkpush/v1/processrequest
  - B2C:       POST /mpesa/b2c/v3/paymentrequest
  - Token:     GET  /oauth/v1/generate?grant_type=client_credentials (Basic auth)
All requests must be logged in Payment.raw_request / raw_response.
"""
import base64
import hashlib
import time
from datetime import datetime
from decimal import Decimal

from django.conf import settings

from .models import (
    PaymentProvider, PaymentPurpose, PaymentStatus, Payment,
)


MPESA_STUB = getattr(settings, 'MPESA_ENV', 'stub') == 'stub'


def _timestamp():
    return datetime.now().strftime('%Y%m%d%H%M%S')


def _password(shortcode, passkey, ts):
    raw = f"{shortcode}{passkey}{ts}".encode()
    return base64.b64encode(raw).decode()


def stk_push(phone, amount, account_reference, description=''):
    """
    Initiate STK push. Returns dict:
      { 'success': bool, 'provider_ref': str, 'raw': {...}, 'error': str|None }
    In stub mode, provider_ref is a deterministic fake CheckoutRequestID.
    """
    amount = Decimal(amount)
    if amount < 1:
        return {'success': False, 'provider_ref': '', 'raw': {}, 'error': 'amount < 1'}

    ts = _timestamp()
    if MPESA_STUB:
        checkout_id = 'ws_CO_' + hashlib.md5(
            f"{phone}:{amount}:{ts}".encode()
        ).hexdigest()[:20]
        return {
            'success': True,
            'provider_ref': checkout_id,
            'raw': {
                'MerchantRequestID': f"stub-{ts}",
                'CheckoutRequestID': checkout_id,
                'ResponseCode': '0',
                'ResponseDescription': 'Success. Request accepted for processing',
                'CustomerMessage': 'Success. Request accepted for processing',
            },
            'error': None,
        }

    # ---- Real call ----
    import requests
    base = getattr(settings, 'MPESA_BASE_URL')
    shortcode = getattr(settings, 'MPESA_SHORTCODE')
    passkey = getattr(settings, 'MPESA_PASSKEY')
    callback = getattr(settings, 'MPESA_CALLBACK_URL')

    token = _get_access_token()
    payload = {
        'BusinessShortCode': shortcode,
        'Password': _password(shortcode, passkey, ts),
        'Timestamp': ts,
        'TransactionType': 'CustomerPayBillOnline',
        'Amount': int(amount),
        'PartyA': phone,
        'PartyB': shortcode,
        'PhoneNumber': phone,
        'CallBackURL': callback,
        'AccountReference': account_reference[:12],
        'TransactionDesc': (description or 'AgriTask')[:13],
    }
    try:
        r = requests.post(f"{base}/mpesa/stkpush/v1/processrequest",
                          json=payload,
                          headers={'Authorization': f'Bearer {token}'},
                          timeout=20)
        data = r.json()
        ok = data.get('ResponseCode') == '0'
        return {
            'success': ok,
            'provider_ref': data.get('CheckoutRequestID', ''),
            'raw': data,
            'error': None if ok else data.get('ResponseDescription', 'error'),
        }
    except Exception as e:
        return {'success': False, 'provider_ref': '', 'raw': {}, 'error': str(e)}


def b2c_payout(phone, amount, remarks=''):
    """Send money to a worker. Same return shape as stk_push()."""
    amount = Decimal(amount)
    if amount < 1:
        return {'success': False, 'provider_ref': '', 'raw': {}, 'error': 'amount < 1'}

    if MPESA_STUB:
        conv_id = 'AG_' + hashlib.md5(
            f"payout:{phone}:{amount}:{time.time()}".encode()
        ).hexdigest()[:20]
        return {
            'success': True,
            'provider_ref': conv_id,
            'raw': {
                'ConversationID': conv_id,
                'OriginatorConversationID': f"stub-{conv_id[:8]}",
                'ResponseCode': '0',
                'ResponseDescription': 'Accept the service request successfully.',
            },
            'error': None,
        }

    import requests
    base = getattr(settings, 'MPESA_BASE_URL')
    initiator = getattr(settings, 'MPESA_B2C_INITIATOR', '')
    security_cred = getattr(settings, 'MPESA_B2C_SECURITY_CREDENTIAL', '')
    shortcode = getattr(settings, 'MPESA_B2C_SHORTCODE', getattr(settings, 'MPESA_SHORTCODE'))
    callback = getattr(settings, 'MPESA_B2C_CALLBACK_URL', getattr(settings, 'MPESA_CALLBACK_URL'))

    token = _get_access_token()
    payload = {
        'InitiatorName': initiator,
        'SecurityCredential': security_cred,
        'CommandID': 'BusinessPayment',
        'Amount': int(amount),
        'PartyA': shortcode,
        'PartyB': phone,
        'Remarks': (remarks or 'AgriTask payout')[:100],
        'QueueTimeOutURL': callback.replace('/b2c/result/', '/b2c/timeout/'),
        'ResultURL': callback.replace('/b2c/timeout/', '/b2c/result/'),
        'Occasion': 'AgriTask',
    }
    try:
        r = requests.post(f"{base}/mpesa/b2c/v3/paymentrequest",
                          json=payload,
                          headers={'Authorization': f'Bearer {token}'},
                          timeout=20)
        data = r.json()
        ok = data.get('ResponseCode') == '0'
        return {
            'success': ok,
            'provider_ref': data.get('ConversationID', ''),
            'raw': data,
            'error': None if ok else data.get('errorMessage', 'error'),
        }
    except Exception as e:
        return {'success': False, 'provider_ref': '', 'raw': {}, 'error': str(e)}


def _get_access_token():
    import requests
    base = getattr(settings, 'MPESA_BASE_URL')
    key = getattr(settings, 'MPESA_CONSUMER_KEY')
    secret = getattr(settings, 'MPESA_CONSUMER_SECRET')
    creds = base64.b64encode(f"{key}:{secret}".encode()).decode()
    r = requests.get(f"{base}/oauth/v1/generate?grant_type=client_credentials",
                     headers={'Authorization': f'Basic {creds}'}, timeout=15)
    return r.json().get('access_token', '')


def verify_callback_signature(request):
    """
    Daraja doesn't sign callbacks natively. The recommended pattern is:
      - HTTPS only
      - Validate source IP against Safaricom's published range
      - Validate payload shape against the expected schema
    For this MVP, we verify the IP allowlist when configured, else accept
    (dev). Always require HTTPS in prod (checked at the webserver).
    """
    allowed_ips = getattr(settings, 'MPESA_ALLOWED_IPS', [])
    if not allowed_ips:
        return True
    remote = request.META.get('REMOTE_ADDR', '')
    return remote in allowed_ips


def normalize_stk_callback(payload):
    """
    Input (Daraja STK result callback):
      { "Body": { "stkCallback": {
          "MerchantRequestID": "...", "CheckoutRequestID": "...",
          "ResultCode": 0, "ResultDesc": "...",
          "CallbackMetadata": {"Item": [{"Name":"Amount","Value":1}, ...]}
      }}}
    Output: { 'provider_ref': str, 'success': bool, 'receipt': str, 'phone': str,
              'amount': Decimal|None, 'reason': str }
    """
    body = (payload or {}).get('Body', {}).get('stkCallback', {})
    ref = body.get('CheckoutRequestID', '')
    code = body.get('ResultCode')
    success = code in (0, '0')
    receipt = ''
    phone = ''
    amount = None
    for item in (body.get('CallbackMetadata') or {}).get('Item', []) or []:
        name = item.get('Name')
        val = item.get('Value')
        if name == 'MpesaReceiptNumber':
            receipt = str(val)
        elif name == 'PhoneNumber':
            phone = str(val)
        elif name == 'Amount':
            try:
                amount = Decimal(str(val))
            except Exception:
                amount = None
    return {
        'provider_ref': ref,
        'success': success,
        'receipt': receipt,
        'phone': phone,
        'amount': amount,
        'reason': body.get('ResultDesc', ''),
    }


def normalize_b2c_result(payload):
    """
    Input (Daraja B2C result):
      {"Result":{"ResultCode":0,"ResultDesc":"...","ConversationID":"...",
                 "OriginatorConversationID":"...","TransactionID":"...",
                 "ResultParameters":{"ResultParameter":[{...}]}}}
    """
    r = (payload or {}).get('Result', {})
    code = r.get('ResultCode')
    success = code in (0, '0')
    params = {p.get('Key'): p.get('Value')
              for p in (r.get('ResultParameters') or {}).get('ResultParameter', []) or []}
    return {
        'provider_ref': r.get('ConversationID', ''),
        'success': success,
        'receipt': str(r.get('TransactionID', '') or params.get('TransactionReceipt', '')),
        'amount': params.get('TransactionAmount'),
        'reason': r.get('ResultDesc', ''),
    }