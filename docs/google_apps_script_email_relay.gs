/**
 * DermaScan AI — Free HTTPS Email OTP Relay (Google Apps Script)
 *
 * Why: Free cloud tiers (such as Render Free Web Services) block outbound
 * TCP SMTP ports (25, 465, 587). Deploying this tiny script as a Google Apps
 * Script Web App delivers OTP emails from your Gmail over HTTPS Port 443.
 *
 * Setup (takes ~60 seconds):
 * 1. Visit https://script.google.com and create a new project.
 * 2. Paste this file, set EXPECTED_SECRET to any random passphrase.
 * 3. Click Deploy -> New deployment -> Web app -> Execute as: Me -> Who has access: Anyone.
 * 4. Copy the Web App URL into Render env var EMAIL_WEBHOOK_URL and the passphrase into EMAIL_WEBHOOK_SECRET.
 */

const EXPECTED_SECRET = 'REPLACE_WITH_YOUR_SECRET_PASSPHRASE';

function doPost(e) {
  try {
    const body = JSON.parse(e.postData.contents || '{}');
    if (EXPECTED_SECRET && EXPECTED_SECRET !== 'REPLACE_WITH_YOUR_SECRET_PASSPHRASE') {
      if (body.secret !== EXPECTED_SECRET) {
        return ContentService.createTextOutput(
          JSON.stringify({ ok: false, error: 'Unauthorized relay secret' })
        ).setMimeType(ContentService.MimeType.JSON);
      }
    }
    const to = String(body.to || '').trim();
    const subject = String(body.subject || 'DermaScan AI Verification Code');
    const text = String(body.text || '');
    const html = String(body.html || '');
    if (!to) {
      return ContentService.createTextOutput(
        JSON.stringify({ ok: false, error: 'Missing recipient email' })
      ).setMimeType(ContentService.MimeType.JSON);
    }
    MailApp.sendEmail({
      to: to,
      subject: subject,
      body: text,
      htmlBody: html || undefined,
      name: 'DermaScan AI',
    });
    return ContentService.createTextOutput(
      JSON.stringify({ ok: true })
    ).setMimeType(ContentService.MimeType.JSON);
  } catch (err) {
    return ContentService.createTextOutput(
      JSON.stringify({ ok: false, error: String(err) })
    ).setMimeType(ContentService.MimeType.JSON);
  }
}
