import os
import smtplib
import ssl
from email.message import EmailMessage

from fastapi import HTTPException


def send_code(email, code, action):
    sender = os.getenv('QQ_SMTP_EMAIL')
    password = os.getenv('QQ_SMTP_AUTH_CODE')
    if not sender or not password:
        raise HTTPException(503, '邮件服务尚未配置')
    message = EmailMessage()
    message['From'] = sender
    message['To'] = email
    message['Subject'] = f'AI 搭，上爱搭 · {action}验证码'
    message.set_content(f'{action}验证码：{code}。10 分钟内有效。')
    try:
        with smtplib.SMTP_SSL('smtp.qq.com', 465, timeout=10, context=ssl.create_default_context()) as smtp:
            smtp.login(sender, password)
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise HTTPException(503, '验证码发送失败，请稍后再试') from exc
