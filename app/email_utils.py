import re
import socket
import smtplib
import threading
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from flask import current_app, url_for

SMTP_EMAIL = "clipchamp026@gmail.com"
SMTP_PASSWORD = "bkojlvzoqahsinzy"

def verify_email_existence(email):
    # 1. Regex validation
    pattern = r'^[\w\.-]+@[\w\.-]+\.\w+$'
    if not re.match(pattern, email):
        return False, "Invalid email format."
        
    try:
        if current_app.config.get("TESTING"):
            return True, ""
    except Exception:
        pass
        
    domain = email.split('@')[1]
    if domain.lower() != "gmail.com":
        # For non-gmail domains, verify if the domain resolves in DNS
        try:
            socket.gethostbyname(domain)
            return True, ""
        except socket.gaierror:
            return False, f"Domain '{domain}' does not exist."
            
    # For Gmail specifically: query the official Gmail incoming mail servers
    try:
        server = smtplib.SMTP("gmail-smtp-in.l.google.com", 25, timeout=4)
        server.helo("gmail.com")
        server.mail(SMTP_EMAIL)
        code, message = server.rcpt(email)
        server.quit()
        if code == 250:
            return True, ""
        elif code == 550:
            return False, "This Gmail address does not exist."
        else:
            # Fallback to domain check if we get an unexpected SMTP response code
            raise Exception("Unexpected SMTP response")
    except Exception:
        # Fallback to domain DNS check if connection fails or is blocked
        try:
            socket.gethostbyname(domain)
            return True, ""
        except socket.gaierror:
            return False, "Domain does not exist."

def send_notification_email(to_email, subject, html_content):
    try:
        if current_app.config.get("TESTING"):
            return True, ""
    except Exception:
        pass

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"ROOM/BOARD <{SMTP_EMAIL}>"
    msg["To"] = to_email
    
    part = MIMEText(html_content, "html")
    msg.attach(part)
    
    try:
        server = smtplib.SMTP("smtp.gmail.com", 587, timeout=10)
        server.starttls()
        server.login(SMTP_EMAIL, SMTP_PASSWORD)
        server.sendmail(SMTP_EMAIL, to_email, msg.as_string())
        server.quit()
        return True, ""
    except Exception as e:
        try:
            import os
            os.makedirs("instance", exist_ok=True)
            with open("instance/sent_emails.log", "a", encoding="utf-8") as f:
                f.write(f"\n========================================\n")
                f.write(f"TO: {to_email}\n")
                f.write(f"SUBJECT: {subject}\n")
                f.write(f"CONTENT:\n{html_content}\n")
                f.write(f"========================================\n")
        except Exception:
            pass
        return False, str(e)

def send_email_async(to_email, subject, html_content):
    if not to_email or to_email.strip().lower() == "none" or "@" not in to_email:
        return
    # Run email send in a background thread to prevent blocking HTTP requests
    app = current_app._get_current_object()
    def send_thread(app_context_app):
        with app_context_app.app_context():
            success, err = send_notification_email(to_email, subject, html_content)
            if not success:
                app_context_app.logger.error(f"Failed to send email to {to_email}: {err}")

    threading.Thread(target=send_thread, args=(app,)).start()

def get_reschedule_requested_html(receiver_name, sender_name, room_name, reason, original_time, proposed_time, bookings_url):
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Reschedule Request</title>
</head>
<body style="margin: 0; padding: 0; background-color: #13151A; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;">
  <table width="100%" border="0" cellspacing="0" cellpadding="0" style="background-color: #13151A; padding: 40px 10px;">
    <tr>
      <td align="center">
        <table width="100%" max-width="600" style="max-width: 600px; background-color: #20242B; border: 3px solid #20242B; box-shadow: 6px 6px 0px #000; border-radius: 12px; overflow: hidden; padding: 30px; text-align: left;">
          <tr>
            <td style="font-family: monospace; font-size: 24px; font-weight: bold; color: #DADAD4; border-bottom: 2px solid #363E4D; padding-bottom: 15px; letter-spacing: 2px; text-transform: uppercase;">
              ROOM<span style="color: #2742F5; font-style: italic;">/</span>BOARD
            </td>
          </tr>
          <tr>
            <td style="padding-top: 25px; font-size: 16px; color: #DADAD4; line-height: 1.6;">
              <p style="margin-top: 0; font-size: 18px; font-weight: bold;">Hello {receiver_name},</p>
              <p><strong>{sender_name}</strong> is asking to shift one of your booked slots.</p>
              
              <!-- Sticky note style card -->
              <table width="100%" border="0" cellspacing="0" cellpadding="20" style="background-color: #FFD60A; border: 3px solid #20242B; box-shadow: 4px 4px 0px #000; margin: 25px 0; border-radius: 6px; font-family: monospace; color: #20242B;">
                <tr>
                  <td>
                    <div style="font-size: 18px; font-weight: bold; margin-bottom: 8px; border-bottom: 1px dashed #20242B; padding-bottom: 5px;">📌 RESCHEDULE NOTE</div>
                    <div style="font-size: 14px; margin-bottom: 15px;"><strong>Room:</strong> {room_name}<br><strong>Reason:</strong> {reason}</div>
                    
                    <div style="font-size: 13px; font-weight: bold; text-transform: uppercase; color: #555;">Current Time:</div>
                    <div style="font-size: 14px; margin-bottom: 12px;">{original_time}</div>
                    
                    <div style="font-size: 13px; font-weight: bold; text-transform: uppercase; color: #2742F5;">Proposed Time:</div>
                    <div style="font-size: 15px; font-weight: bold;">{proposed_time}</div>
                  </td>
                </tr>
              </table>

              <p style="margin-bottom: 30px;">You can review, accept, or decline this reschedule request directly on your notes board.</p>
              
              <table width="100%" border="0" cellspacing="0" cellpadding="0">
                <tr>
                  <td align="center">
                    <a href="{bookings_url}" style="display: inline-block; background-color: #2742F5; color: #ffffff; text-decoration: none; padding: 12px 30px; font-size: 15px; font-weight: bold; font-family: monospace; border: 3px solid #20242B; box-shadow: 4px 4px 0px #000; border-radius: 4px; letter-spacing: 1px; text-transform: uppercase; cursor: pointer;">
                      Open My Notes ✎
                    </a>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding-top: 40px; font-family: monospace; font-size: 11px; color: #8F9CAE; border-top: 1px dashed #363E4D; margin-top: 30px; text-align: center;">
              Notes are sacred — peel responsibly · ROOM/BOARD
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""

def get_reschedule_resolved_html(receiver_name, responder_name, room_name, proposed_time, status):
    status_text = status.upper()
    note_color = "#9FE8B8" if status == "accepted" else "#FF9AA8"
    status_label = "✅ ACCEPTED & MOVED" if status == "accepted" else "❌ DECLINED"
    message_text = (
        f"Your request has been approved, and the initial booking has been shifted to the proposed slot"
        if status == "accepted"
        else f"Your request has been <strong>declined</strong>. Your booking remains at the original time."
    )

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Reschedule Request Status Update</title>
</head>
<body style="margin: 0; padding: 0; background-color: #13151A; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;">
  <table width="100%" border="0" cellspacing="0" cellpadding="0" style="background-color: #13151A; padding: 40px 10px;">
    <tr>
      <td align="center">
        <table width="100%" max-width="600" style="max-width: 600px; background-color: #20242B; border: 3px solid #20242B; box-shadow: 6px 6px 0px #000; border-radius: 12px; overflow: hidden; padding: 30px; text-align: left;">
          <tr>
            <td style="font-family: monospace; font-size: 24px; font-weight: bold; color: #DADAD4; border-bottom: 2px solid #363E4D; padding-bottom: 15px; letter-spacing: 2px; text-transform: uppercase;">
              ROOM<span style="color: #2742F5; font-style: italic;">/</span>BOARD
            </td>
          </tr>
          <tr>
            <td style="padding-top: 25px; font-size: 16px; color: #DADAD4; line-height: 1.6;">
              <p style="margin-top: 0; font-size: 18px; font-weight: bold;">Hello {receiver_name},</p>
              <p>We have an update regarding your reschedule request for <strong>{room_name}</strong>.</p>
              
              <!-- Sticky note style card -->
              <table width="100%" border="0" cellspacing="0" cellpadding="20" style="background-color: {note_color}; border: 3px solid #20242B; box-shadow: 4px 4px 0px #000; margin: 25px 0; border-radius: 6px; font-family: monospace; color: #20242B;">
                <tr>
                  <td>
                    <div style="font-size: 18px; font-weight: bold; margin-bottom: 8px; border-bottom: 1px dashed #20242B; padding-bottom: 5px;">{status_label}</div>
                    <div style="font-size: 14px; margin-bottom: 10px;"><strong>Room:</strong> {room_name}</div>
                    <div style="font-size: 14px; margin-bottom: 5px;"><strong>Proposed Slot:</strong> {proposed_time}</div>
                  </td>
                </tr>
              </table>

              <p style="margin-bottom: 30px;">{message_text}</p>
            </td>
          </tr>
          <tr>
            <td style="padding-top: 40px; font-family: monospace; font-size: 11px; color: #8F9CAE; border-top: 1px dashed #363E4D; margin-top: 30px; text-align: center;">
              Notes are sacred — peel responsibly · ROOM/BOARD
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""


def get_slot_requested_html(receiver_name, sender_name, room_name, original_booking_title, original_meeting_date, original_meeting_time, slot_time, reason, bookings_url):
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Slot Booking Request</title>
</head>
<body style="margin: 0; padding: 0; background-color: #13151A; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;">
  <table width="100%" border="0" cellspacing="0" cellpadding="0" style="background-color: #13151A; padding: 40px 10px;">
    <tr>
      <td align="center">
        <table width="100%" max-width="600" style="max-width: 600px; background-color: #20242B; border: 3px solid #20242B; box-shadow: 6px 6px 0px #000; border-radius: 12px; overflow: hidden; padding: 30px; text-align: left;">
          <tr>
            <td style="font-family: monospace; font-size: 24px; font-weight: bold; color: #DADAD4; border-bottom: 2px solid #363E4D; padding-bottom: 15px; letter-spacing: 2px; text-transform: uppercase;">
              ROOM<span style="color: #2742F5; font-style: italic;">/</span>BOARD
            </td>
          </tr>
          <tr>
            <td style="padding-top: 25px; font-size: 16px; color: #DADAD4; line-height: 1.6;">
              <p style="margin-top: 0; font-size: 18px; font-weight: bold;">Hello {receiver_name},</p>
              <p><strong>{sender_name}</strong> is requesting to book a slot during your meeting:</p>
              
              <!-- Formatted meeting details -->
              <table border="0" cellspacing="0" cellpadding="4" style="margin: 15px 0 25px 0; font-family: monospace; color: #DADAD4; font-size: 14px; line-height: 1.4;">
                <tr>
                  <td style="font-weight: bold; color: #8F9CAE; padding-right: 15px; width: 80px; vertical-align: top;">Room:</td>
                  <td style="color: #DADAD4; vertical-align: top;">{room_name}</td>
                </tr>
                <tr>
                  <td style="font-weight: bold; color: #8F9CAE; padding-right: 15px; vertical-align: top;">Date:</td>
                  <td style="color: #DADAD4; vertical-align: top;">{original_meeting_date}</td>
                </tr>
                <tr>
                  <td style="font-weight: bold; color: #8F9CAE; padding-right: 15px; vertical-align: top;">Time:</td>
                  <td style="color: #DADAD4; vertical-align: top;">{original_meeting_time}</td>
                </tr>
              </table>
              
              <!-- Sticky note style card -->
              <table width="100%" border="0" cellspacing="0" cellpadding="20" style="background-color: #FFD60A; border: 3px solid #20242B; box-shadow: 4px 4px 0px #000; margin: 25px 0; border-radius: 6px; font-family: monospace; color: #20242B;">
                <tr>
                  <td>
                    <div style="font-size: 18px; font-weight: bold; margin-bottom: 8px; border-bottom: 1px dashed #20242B; padding-bottom: 5px;">⧉ SLOT REQUEST</div>
                    <div style="font-size: 14px; margin-bottom: 15px;"><strong>Room:</strong> {room_name}<br><strong>Title/Reason:</strong> {reason}</div>
                    
                    <div style="font-size: 13px; font-weight: bold; text-transform: uppercase; color: #2742F5;">Requested Slot Time:</div>
                    <div style="font-size: 15px; font-weight: bold;">{slot_time}</div>
                  </td>
                </tr>
              </table>

              <p style="margin-bottom: 30px;">You can review, accept, or decline this slot request directly on your notes board.</p>
              
              <table width="100%" border="0" cellspacing="0" cellpadding="0">
                <tr>
                  <td align="center">
                    <a href="{bookings_url}" style="display: inline-block; background-color: #2742F5; color: #ffffff; text-decoration: none; padding: 12px 30px; font-size: 15px; font-weight: bold; font-family: monospace; border: 3px solid #20242B; box-shadow: 4px 4px 0px #000; border-radius: 4px; letter-spacing: 1px; text-transform: uppercase; cursor: pointer;">
                      Open My Notes ✎
                    </a>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding-top: 40px; font-family: monospace; font-size: 11px; color: #8F9CAE; border-top: 1px dashed #363E4D; margin-top: 30px; text-align: center;">
              Notes are sacred — peel responsibly · ROOM/BOARD
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""


def get_slot_resolved_html(receiver_name, responder_name, room_name, original_booking_title, slot_time, status):
    note_color = "#34C759" if status == "accepted" else "#FF3B30"
    status_label = "Approved" if status == "accepted" else "Declined"
    message_text = f"Your request has been approved, and the slot has been booked inside the main meeting '{original_booking_title}'." if status == "accepted" else f"Your request to book a slot inside the main meeting '{original_booking_title}' has been declined."

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Slot Request Status Update</title>
</head>
<body style="margin: 0; padding: 0; background-color: #13151A; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;">
  <table width="100%" border="0" cellspacing="0" cellpadding="0" style="background-color: #13151A; padding: 40px 10px;">
    <tr>
      <td align="center">
        <table width="100%" max-width="600" style="max-width: 600px; background-color: #20242B; border: 3px solid #20242B; box-shadow: 6px 6px 0px #000; border-radius: 12px; overflow: hidden; padding: 30px; text-align: left;">
          <tr>
            <td style="font-family: monospace; font-size: 24px; font-weight: bold; color: #DADAD4; border-bottom: 2px solid #363E4D; padding-bottom: 15px; letter-spacing: 2px; text-transform: uppercase;">
              ROOM<span style="color: #2742F5; font-style: italic;">/</span>BOARD
            </td>
          </tr>
          <tr>
            <td style="padding-top: 25px; font-size: 16px; color: #DADAD4; line-height: 1.6;">
              <p style="margin-top: 0; font-size: 18px; font-weight: bold;">Hello {receiver_name},</p>
              <p>We have an update regarding your slot request for <strong>{room_name}</strong>.</p>
              
              <!-- Sticky note style card -->
              <table width="100%" border="0" cellspacing="0" cellpadding="20" style="background-color: {note_color}; border: 3px solid #20242B; box-shadow: 4px 4px 0px #000; margin: 25px 0; border-radius: 6px; font-family: monospace; color: #20242B;">
                <tr>
                  <td>
                    <div style="font-size: 18px; font-weight: bold; margin-bottom: 8px; border-bottom: 1px dashed #20242B; padding-bottom: 5px;">⧉ SLOT REQUEST {status_label.upper()}</div>
                    <div style="font-size: 14px; margin-bottom: 10px;"><strong>Room:</strong> {room_name}</div>
                    <div style="font-size: 14px; margin-bottom: 5px;"><strong>Slot Time:</strong> {slot_time}</div>
                  </td>
                </tr>
              </table>

              <p style="margin-bottom: 30px;">{message_text}</p>
            </td>
          </tr>
          <tr>
            <td style="padding-top: 40px; font-family: monospace; font-size: 11px; color: #8F9CAE; border-top: 1px dashed #363E4D; margin-top: 30px; text-align: center;">
              Notes are sacred — peel responsibly · ROOM/BOARD
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""
