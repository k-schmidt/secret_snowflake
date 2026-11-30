from __future__ import print_function
from collections import namedtuple
from email.header import Header
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import make_msgid
from html import escape
import logging
import os
from pathlib import Path
import re
from random import Random
import smtplib
import sys
from typing import Dict, Generator, List, Optional, Set, Tuple
from urllib.parse import quote

import pandas as pd

from configs import config

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('secret_snowflake.log'),
        logging.StreamHandler(sys.stdout)
    ]
)

Person = namedtuple('Person', ['name', 'email_address', 'mailing_address', 'gift_ideas'])

EMAIL_REGEX = re.compile(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$')


def validate_email(email: str) -> bool:
    """
    Validate email address format

    Args:
        email: Email address to validate

    Returns:
        True if email format is valid, False otherwise
    """
    if not email or not isinstance(email, str):
        return False
    return EMAIL_REGEX.match(email.strip()) is not None


def validate_dataframe(df: pd.DataFrame) -> List[str]:
    """
    Validate DataFrame structure and contents

    Args:
        df: DataFrame to validate containing participant information

    Returns:
        List of validation error messages (empty list if valid)
    """
    errors = []

    # Check minimum number of participants
    if len(df) < 2:
        errors.append(f"Need at least 2 participants, found {len(df)}")

    # Check required columns exist
    required_columns = ['email_address', 'name', 'mailing_address', 'gift_ideas']
    for col in required_columns:
        if col not in df.columns:
            errors.append(f"Missing required column: {col}")

    if errors:
        return errors

    # Validate each row
    for idx, row in df.iterrows():
        # Check email format
        if not validate_email(row['email_address']):
            errors.append(f"Row {idx}: Invalid email address '{row['email_address']}'")

        # Check required fields are not empty
        if pd.isna(row['name']) or str(row['name']).strip() == '':
            errors.append(f"Row {idx}: Missing name for {row['email_address']}")

        if pd.isna(row['mailing_address']) or str(row['mailing_address']).strip() == '':
            errors.append(f"Row {idx}: Missing mailing address for {row['email_address']}")

        if pd.isna(row['gift_ideas']) or str(row['gift_ideas']).strip() == '':
            errors.append(f"Row {idx}: Missing gift ideas for {row['email_address']}")

    return errors

GIFT_REVEAL_PATH = Path(__file__).resolve().parent / "assets" / "secret-snowflake-gift-reveal.gif"

MSG_TXT = """Happy holidays, {name}!

It’s Secret Snowflake time! This year, you’re shopping for {match_name}.

Email
{match_email}

Mailing address
{match_mailing_address}

Gift inspiration
{match_gift_ideas}

Have fun picking something they’ll love!

Happy gifting,
Kyle & Joyce
"""

MSG_HTML = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Your Secret Snowflake match</title>
  </head>
  <body style="margin:0;background-color:#faf5ef;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">
      <tr>
        <td align="center" style="padding:24px 12px;">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
                 style="max-width:560px;background-color:#ffffff;border:1px solid #e6dcd2;
                        border-radius:16px;">
            <tr>
              <td style="padding:24px 24px 4px;background-color:#8c2336;
                         border-radius:15px 15px 0 0;">
                <h1 style="margin:0;color:#ffffff;font:normal 30px/1.2 Georgia,serif;">
                  <span aria-hidden="true">❄</span> Secret Snowflake
                </h1>
                <img src="cid:{gift_reveal_id}" alt="" width="232" height="136"
                     style="display:block;max-width:100%;height:auto;margin:0 auto;border:0;">
              </td>
            </tr>
            <tr>
              <td style="padding:24px;color:#24362b;font:16px/1.55 Arial,sans-serif;">
                <p style="margin:0 0 16px;">Happy holidays, {name}!</p>
                <p style="margin:0 0 16px;">It’s Secret Snowflake time!</p>
                <div style="padding:16px;background-color:#eaf3eb;border-radius:10px;">
                  <p style="margin:0;">This year, you’re shopping for</p>
                  <h2 style="margin:2px 0 16px;color:#174b32;font:normal 26px/1.2 Georgia,serif;">
                    {match_name}
                  </h2>
                  <p style="margin:0 0 12px;overflow-wrap:anywhere;">
                    <strong>Email</strong><br>
                    <a href="mailto:{match_email_href}" style="color:#174b32;">{match_email}</a>
                  </p>
                  <p style="margin:0 0 12px;">
                    <strong>Mailing address</strong><br>{match_mailing_address}
                  </p>
                  <p style="margin:0;overflow-wrap:anywhere;">
                    <strong>Gift inspiration</strong><br>{match_gift_ideas}
                  </p>
                </div>
                <p style="margin:20px 0 16px;">
                  Have fun picking something they’ll love!
                </p>
                <p style="margin:0;">Happy gifting,<br>Kyle &amp; Joyce</p>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>
"""

def send_email(giver: Person, receiver: Person) -> bool:
    """
    Generate and send email to giving person

    Args:
        giver: Person who will give the gift
        receiver: Person who will receive the gift

    Returns:
        True if email sent successfully, False otherwise
    """
    try:
        message = MIMEMultipart("alternative")
        message["Subject"] = Header("Psst… your Secret Snowflake match is here ❄", "utf-8")
        message["From"] = config.GMAIL_EMAIL
        message["To"] = giver.email_address
        details = {
            "name": giver.name,
            "match_name": receiver.name,
            "match_email": receiver.email_address,
            "match_mailing_address": receiver.mailing_address,
            "match_gift_ideas": receiver.gift_ideas,
        }
        html_details = {
            key: "<br>\n".join(escape(str(value)).splitlines()) for key, value in details.items()
        }
        gift_reveal_id = make_msgid(domain="secret-snowflake.example")
        html = MSG_HTML.format(
            match_email_href=quote(receiver.email_address, safe="@"),
            gift_reveal_id=gift_reveal_id[1:-1],
            **html_details,
        )
        gift_reveal = MIMEImage(GIFT_REVEAL_PATH.read_bytes(), _subtype="gif")
        gift_reveal["Content-ID"] = gift_reveal_id
        gift_reveal["Content-Disposition"] = "inline"

        html_with_gif = MIMEMultipart("related", type="text/html")
        html_with_gif.attach(MIMEText(html, "html", "utf-8"))
        html_with_gif.attach(gift_reveal)
        message.attach(MIMEText(MSG_TXT.format(**details), "plain", "utf-8"))
        message.attach(html_with_gif)

        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(config.GMAIL_EMAIL, config.GMAIL_PW)
            server.sendmail(
                config.GMAIL_EMAIL, giver.email_address, message.as_string()
            )

        logging.info(f"✓ Email sent to {giver.name} ({giver.email_address})")
        return True

    except smtplib.SMTPAuthenticationError as e:
        logging.error(f"✗ SMTP Authentication failed: {e}")
        logging.error("Check your GMAIL_EMAIL and GMAIL_PW in .env file")
        return False
    except smtplib.SMTPException as e:
        logging.error(f"✗ Failed to send email to {giver.name} ({giver.email_address}): {e}")
        return False
    except Exception as e:
        logging.error(f"✗ Unexpected error sending email to {giver.name}: {e}")
        return False

def gen_matches(
    df: pd.DataFrame,
    random_seed: Optional[int] = None
) -> Generator[Tuple[Person, Person], None, None]:
    """
    Find a complete one-to-one draw before yielding assignments.

    Args:
        df: DataFrame of candidates
        random_seed: Optional seed for a reproducible draw
    """
    people = {
        row.email_address: Person(row.name, row.email_address, row.mailing_address, row.gift_ideas)
        for row in df.itertuples(index=False)
    }
    forbidden_pairs = {
        (giver.casefold(), receiver.casefold())
        for giver, receiver in config.NO_MATCH_LIST
        if giver and receiver
    }
    normalized_emails = {email: email.casefold() for email in people}
    rng = Random(random_seed)
    candidates: Dict[str, List[str]] = {}
    for giver in people:
        recipients = [
            receiver for receiver in people
            if receiver != giver
            and (normalized_emails[giver], normalized_emails[receiver]) not in forbidden_pairs
        ]
        rng.shuffle(recipients)
        candidates[giver] = recipients

    givers_by_receiver: Dict[str, str] = {}

    def assign_receiver(giver: str, visited: Set[str]) -> bool:
        """Find a receiver for a giver, reassigning earlier givers along the way."""
        for receiver in candidates[giver]:
            if receiver in visited:
                continue
            visited.add(receiver)
            previous_giver = givers_by_receiver.get(receiver)
            if previous_giver is None or assign_receiver(previous_giver, visited):
                givers_by_receiver[receiver] = giver
                return True
        return False

    giver_order = list(people)
    rng.shuffle(giver_order)
    for giver in giver_order:
        if not assign_receiver(giver, set()):
            raise RuntimeError("No complete draw is possible with the current NO_MATCH_LIST.")

    receivers_by_giver = {giver: receiver for receiver, giver in givers_by_receiver.items()}
    for email, giver in people.items():
        yield giver, people[receivers_by_giver[email]]

def main(responses_path: str) -> None:
    """
    Preview a draw and send its assignments after terminal confirmation.

    Args:
        responses_path: Path to input csv
    """
    logging.info("=" * 60)
    logging.info("Starting Secret Snowflake matching process")
    logging.info("=" * 60)

    # Check for optional random seed for reproducibility
    random_seed = None
    if os.getenv('RANDOM_SEED'):
        try:
            random_seed = int(os.getenv('RANDOM_SEED'))
            logging.info(f"Using random seed: {random_seed} (for reproducible matching)")
        except ValueError:
            logging.warning("RANDOM_SEED in .env is not a valid integer, ignoring")

    # Check if responses file exists
    try:
        logging.info(f"Reading participant data from: {responses_path}")
        df = pd.read_csv(
            responses_path,
            names=['timestamp', 'email_address', 'name', 'mailing_address', 'gift_ideas', 'optional_no_match'],
            skiprows=1,
        )
    except FileNotFoundError:
        logging.error(f"File not found: {responses_path}")
        logging.error("Please ensure the CSV file exists at the specified path")
        sys.exit(1)
    except pd.errors.EmptyDataError:
        logging.error(f"File is empty: {responses_path}")
        sys.exit(1)
    except Exception as e:
        logging.error(f"Error reading CSV file: {e}")
        sys.exit(1)

    # Remove duplicates
    original_count = len(df)
    df = df.drop_duplicates(subset='email_address', keep='first', ignore_index=True)
    if len(df) < original_count:
        duplicates_removed = original_count - len(df)
        logging.warning(f"Removed {duplicates_removed} duplicate email(s)")

    logging.info(f"Loaded {len(df)} participants")

    # Validate data
    validation_errors = validate_dataframe(df)
    if validation_errors:
        logging.error("Data validation failed:")
        for error in validation_errors:
            logging.error(f"  - {error}")
        sys.exit(1)

    logging.info("Data validation passed")

    # Generate matches
    try:
        logging.info("Generating matches...")
        matches = list(gen_matches(df, random_seed=random_seed))
        logging.info(f"Successfully generated {len(matches)} matches")

        # Validate that we have exactly one match per participant
        if len(matches) != len(df):
            error_msg = (
                f"Match validation failed: expected {len(df)} matches "
                f"but generated {len(matches)}"
            )
            logging.error(error_msg)
            raise RuntimeError(error_msg)
    except RuntimeError as e:
        logging.error(f"Failed to generate matches: {e}")
        sys.exit(1)
    except Exception as e:
        logging.error(f"Unexpected error during match generation: {e}")
        sys.exit(1)

    print("\nReview matches (giver -> recipient)")
    for giver, receiver in matches:
        print(
            f"  {giver.name} <{giver.email_address}> -> "
            f"{receiver.name} <{receiver.email_address}>"
        )

    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        logging.info("Preview only. Email delivery requires an interactive terminal.")
        return

    try:
        confirmation = input("\nType SEND to email these matches, or press Enter to cancel. ")
    except (EOFError, KeyboardInterrupt):
        confirmation = ""

    if confirmation != "SEND":
        logging.info("Email delivery cancelled.")
        return

    if not config.GMAIL_EMAIL or not config.GMAIL_PW:
        logging.error("Missing Gmail credentials in .env file")
        logging.error("Please ensure GMAIL_EMAIL and GMAIL_PW are set in .env")
        sys.exit(1)

    # Send emails and track results
    logging.info("Sending emails...")
    successful_emails = []
    failed_emails = []

    for giver, receiver in matches:
        success = send_email(giver, receiver)
        if success:
            successful_emails.append(giver.email_address)
        else:
            failed_emails.append(giver.email_address)

    # Summary
    logging.info("=" * 60)
    logging.info("Email sending complete")
    logging.info(f"Successfully sent: {len(successful_emails)}/{len(matches)}")
    if failed_emails:
        logging.warning(f"Failed to send: {len(failed_emails)}/{len(matches)}")
        logging.warning("Failed recipients:")
        for email in failed_emails:
            logging.warning(f"  - {email}")
    logging.info("=" * 60)


if __name__ == '__main__':
    main(config.PATH_RESPONSES)
