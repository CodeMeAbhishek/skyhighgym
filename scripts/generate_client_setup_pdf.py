"""Generate VFG client setup guide PDF into docs/."""

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, ListFlowable, ListItem


def build_pdf(output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
        title='VFG — Client Setup Guide',
        author='MacWin Productions',
    )

    styles = getSampleStyleSheet()
    title = ParagraphStyle(
        'TitleCustom',
        parent=styles['Heading1'],
        fontSize=18,
        spaceAfter=8,
        textColor='#1a1a1a',
    )
    h2 = ParagraphStyle(
        'H2Custom',
        parent=styles['Heading2'],
        fontSize=13,
        spaceBefore=14,
        spaceAfter=6,
        textColor='#222222',
    )
    body = ParagraphStyle(
        'BodyCustom',
        parent=styles['Normal'],
        fontSize=10,
        leading=14,
        spaceAfter=6,
    )
    note = ParagraphStyle(
        'NoteCustom',
        parent=styles['Normal'],
        fontSize=9,
        leading=12,
        textColor='#444444',
        spaceAfter=6,
    )

    story = []
    story.append(Paragraph('Vision Fitness GYM (VFG)', title))
    story.append(Paragraph('Client Computer Setup Guide', styles['Heading2']))
    story.append(Paragraph(
        'Prepared by MacWin Productions — keep this PDF with the application folder.',
        note,
    ))
    story.append(Spacer(1, 0.3 * cm))

    story.append(Paragraph('1. What you received', h2))
    story.append(Paragraph(
        'You should have a folder named <b>VisionFitnessGYM</b> containing at least:',
        body,
    ))
    story.append(ListFlowable([
        ListItem(Paragraph('<b>VisionFitnessGYM.exe</b> — main application', body)),
        ListItem(Paragraph('<b>db.sqlite3</b> — empty starter database (no member data)', body)),
        ListItem(Paragraph('<b>.env</b> — configuration (emails, passwords, brand settings)', body)),
        ListItem(Paragraph('This setup guide PDF', body)),
    ], bulletType='bullet', leftIndent=15))

    story.append(Paragraph('2. Install / place the software', h2))
    story.append(ListFlowable([
        ListItem(Paragraph('Copy the entire <b>VisionFitnessGYM</b> folder to a permanent location '
                           '(example: <b>C:\\VisionFitnessGYM</b> or Documents).', body)),
        ListItem(Paragraph('Do not move only the .exe — keep all files in the same folder.', body)),
        ListItem(Paragraph('Optional: create a desktop shortcut to <b>VisionFitnessGYM.exe</b>.', body)),
        ListItem(Paragraph('Windows may ask for firewall/network permission the first time — allow it '
                           'so the app can send emails and open in the browser.', body)),
    ], bulletType='bullet', leftIndent=15))

    story.append(Paragraph('3. First launch', h2))
    story.append(ListFlowable([
        ListItem(Paragraph('Double-click <b>VisionFitnessGYM.exe</b>.', body)),
        ListItem(Paragraph('On first run the database may be encrypted for security. '
                           'Follow any on-screen message; this is normal.', body)),
        ListItem(Paragraph('The app opens in your default web browser '
                           '(usually at <b>http://127.0.0.1:8000</b>).', body)),
        ListItem(Paragraph('Keep the application window/process running while you use the software. '
                           'Closing the EXE stops the system.', body)),
    ], bulletType='bullet', leftIndent=15))

    story.append(Paragraph('4. First-time Admin and Staff accounts', h2))
    story.append(Paragraph(
        'The clean install starts with setup-pending Admin and Staff accounts. '
        'Developer login is separate (MacWin support).',
        body,
    ))
    story.append(ListFlowable([
        ListItem(Paragraph('<b>Admin</b> — OTP is sent to the admin email configured in <b>.env</b> '
                           '(typically the owner/manager email).', body)),
        ListItem(Paragraph('<b>Staff</b> — OTP is sent to the gym staff email in <b>.env</b> '
                           '(typically the gym Gmail).', body)),
        ListItem(Paragraph('Open the login page and complete <b>first-time setup</b>: enter OTP, '
                           'then choose a username and password (and confirm password).', body)),
        ListItem(Paragraph('After setup, use those credentials for normal login.', body)),
        ListItem(Paragraph('If you forget username/password later, use '
                           '<b>Forgot username or password?</b> on the login page.', body)),
    ], bulletType='bullet', leftIndent=15))

    story.append(Paragraph('5. Email / invoice setup (important)', h2))
    story.append(Paragraph(
        'VFG uses two email channels. Your installer may already include a configured <b>.env</b>. '
        'If invoices or gym reminders fail, check:',
        body,
    ))
    story.append(ListFlowable([
        ListItem(Paragraph('<b>CLIENT_EMAIL_HOST_PASSWORD</b> — Gmail App Password for the gym inbox '
                           '(used for invoices and member/lead emails from the gym).', body)),
        ListItem(Paragraph('System/developer SMTP is used for login OTPs, login alerts, Excel OTPs, '
                           'and cloud backups (usually managed by MacWin).', body)),
        ListItem(Paragraph('Internet access is required for email and cloud backup.', body)),
        ListItem(Paragraph('Do not share or publish the <b>.env</b> file.', body)),
    ], bulletType='bullet', leftIndent=15))

    story.append(Paragraph('6. Daily use checklist', h2))
    story.append(ListFlowable([
        ListItem(Paragraph('Add members under <b>Members → Add New Member</b>.', body)),
        ListItem(Paragraph('Use CRM for leads; Source/Status lists are pre-filled.', body)),
        ListItem(Paragraph('Print or email invoices from the member payment invoice page.', body)),
        ListItem(Paragraph('If a member has no phone but has email, the list shows an email icon '
                           'instead of WhatsApp for reminders.', body)),
        ListItem(Paragraph('Watch the red info mark on <b>Dashboard</b> when a cloud backup is due '
                           '(never taken, or older than 7 days) and use <b>Take Backup</b>.', body)),
    ], bulletType='bullet', leftIndent=15))

    story.append(Paragraph('7. Backup recommendation', h2))
    story.append(Paragraph(
        'Use <b>Dashboard → Email Backup → Take Backup / Send Backup Now</b> at least once a week. '
        'The backup is emailed to the configured backup address. '
        'Also keep a copy of the whole <b>VisionFitnessGYM</b> folder (including <b>db.sqlite3</b>) on an external drive.',
        body,
    ))

    story.append(Paragraph('8. Troubleshooting', h2))
    story.append(ListFlowable([
        ListItem(Paragraph('<b>App won’t open / blank page:</b> wait a few seconds, refresh the browser, '
                           'or restart VisionFitnessGYM.exe.', body)),
        ListItem(Paragraph('<b>Login OTP not arriving:</b> check spam folder and internet; contact MacWin '
                           'if system SMTP is down.', body)),
        ListItem(Paragraph('<b>Invoice email fails:</b> confirm CLIENT email App Password in <b>.env</b>.', body)),
        ListItem(Paragraph('<b>Database missing:</b> restore <b>db.sqlite3</b> into the same folder as the EXE.', body)),
        ListItem(Paragraph('Do not delete the <b>_internal</b> folder if present — the EXE needs it.', body)),
    ], bulletType='bullet', leftIndent=15))

    story.append(Paragraph('9. Support', h2))
    story.append(Paragraph(
        'Design, Developed &amp; Maintained by <b>MacWin Productions</b><br/>'
        'Email: macwinproductions@gmail.com<br/>'
        'For Vision Fitness GYM (VFG) installations.',
        body,
    ))
    story.append(Spacer(1, 0.5 * cm))
    story.append(Paragraph(
        '© Vision Fitness GYM / MacWin Productions. For authorized client use only.',
        note,
    ))

    doc.build(story)


if __name__ == '__main__':
    root = Path(__file__).resolve().parent.parent
    out = root / 'docs' / 'VFG_Client_Setup_Guide.pdf'
    build_pdf(out)
    print(f'Wrote {out}')
