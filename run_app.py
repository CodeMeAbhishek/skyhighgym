import os
import sys
import webbrowser
import logging
import time
import socket
import getpass
import shutil
import base64
import sqlite3
import atexit
import signal
from pathlib import Path
from contextlib import closing

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Import tkinter for password dialog
try:
    import tkinter as tk
    from tkinter import simpledialog, messagebox
    HAS_TKINTER = True
except ImportError:
    HAS_TKINTER = False
    
# Import cryptography only if available
try:
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    CRYPTO_AVAILABLE = True
except ImportError:
    CRYPTO_AVAILABLE = False
    logging.warning("Cryptography package not available. Database encryption will be limited.")
    
def generate_key_from_password(password, salt=None):
    """Generate a Fernet key from a password using PBKDF2."""
    if not CRYPTO_AVAILABLE:
        logging.error("Cryptography package not available. Cannot generate encryption key.")
        return None, None
        
    if salt is None:
        salt = os.urandom(16)
    
    password_bytes = password.encode('utf-8')
    
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=100000,
    )
    
    key = base64.urlsafe_b64encode(kdf.derive(password_bytes))
    return key, salt
    
def encrypt_database(db_path, password, backup=True):
    """Encrypts an existing SQLite database using Python's cryptography."""
    if not CRYPTO_AVAILABLE:
        logging.error("Cryptography package not available. Cannot encrypt database.")
        return False
        
    try:
        # Ensure database exists
        if not os.path.exists(db_path):
            logging.error(f"Database file not found (path masked for security)")
            return False
            
        # Create backup if requested
        if backup:
            backup_path = f"{db_path}.backup"
            shutil.copy2(db_path, backup_path)
            logging.info(f"Backup created at {backup_path}")
        
        # Generate encryption key from password
        key, salt = generate_key_from_password(password)
        fernet = Fernet(key)
        
        # Read the database file
        with open(db_path, 'rb') as file:
            db_data = file.read()
            
        # Encrypt the data
        encrypted_data = fernet.encrypt(db_data)
        
        # Write the encrypted data back
        encrypted_path = f"{db_path}.enc"
        with open(encrypted_path, 'wb') as file:
            # Store salt at the beginning (16 bytes)
            file.write(salt)
            file.write(encrypted_data)
        
        # Replace the original with the encrypted version
        os.remove(db_path)
        os.rename(encrypted_path, db_path)
        
        logging.info("Database successfully encrypted (path masked for security)")
        return True
        
    except Exception as e:
        logging.error(f"Error encrypting database: {str(e)}")
        return False

def decrypt_database(db_path, password, output_path=None):
    """Decrypts an encrypted database."""
    if not CRYPTO_AVAILABLE:
        logging.error("Cryptography package not available. Cannot decrypt database.")
        return False
        
    try:
        # If no output path specified, create a temporary one
        if output_path is None:
            output_path = f"{db_path}.decrypted"
            
        # Read the encrypted file
        with open(db_path, 'rb') as file:
            # Read the salt (first 16 bytes)
            salt = file.read(16)
            encrypted_data = file.read()
            
        # Generate key from password and salt
        key, _ = generate_key_from_password(password, salt)
        fernet = Fernet(key)
        
        # Decrypt the data
        try:
            decrypted_data = fernet.decrypt(encrypted_data)
        except Exception:
            logging.error("Decryption failed. Incorrect password or corrupted file.")
            return False
            
        # Write the decrypted data
        with open(output_path, 'wb') as file:
            file.write(decrypted_data)
            
        logging.info("Database successfully decrypted (path masked for security)")
        return True
        
    except Exception as e:
        logging.error(f"Error decrypting database: {str(e)}")
        return False

def is_encrypted(db_path):
    """Check if a database is encrypted."""
    try:
        # Try to open with sqlite3 - if it fails, it might be encrypted
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master LIMIT 1")
        cursor.fetchone()
        conn.close()
        return False
    except sqlite3.DatabaseError:
        # If there's an error, check file size and other characteristics
        try:
            # Read the first 16 bytes (where we store salt)
            with open(db_path, 'rb') as file:
                header = file.read(16)
                
            # A valid encrypted file would have our salt
            if len(header) == 16:
                return True
            return False
        except:
            return False
    
# --- Obfuscated password logic ---
# The password is base64-encoded and reversed for simple obfuscation
_OBFUSCATED_PW = 'MzYyQG51bWFuYUh='[::-1]  # base64 of 'Hanuman@623', reversed

def get_embedded_password():
    import base64
    pw = _OBFUSCATED_PW[::-1]  # reverse back
    return base64.b64decode(pw).decode('utf-8')

def mask_path(path):
    """Mask file path for security - only show filename and parent directory name."""
    if not path:
        return "***"
    try:
        path_str = str(path)
        filename = os.path.basename(path_str)
        parent_dir = os.path.basename(os.path.dirname(path_str))
        if parent_dir:
            return f".../{parent_dir}/{filename}"
        return filename
    except Exception:
        return "***"

def show_message_gui(title, message):
    """Show a message box if possible, otherwise print to console."""
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(title, message)
        root.destroy()
    except Exception:
        print(f"{title}: {message}")

# Global variables to store database paths for cleanup
_original_db_path = None
_temp_db_path = None
_db_password = None
_re_encryption_completed = False  # Flag to prevent duplicate re-encryptions

def encrypt_to_file(source_path, target_path, password):
    """Encrypt a database file to a target path without modifying the source."""
    if not CRYPTO_AVAILABLE:
        logging.error("Cryptography package not available. Cannot encrypt database.")
        return False
        
    try:
        # Generate encryption key from password
        key, salt = generate_key_from_password(password)
        fernet = Fernet(key)
        
        # Read the source database file
        with open(source_path, 'rb') as file:
            db_data = file.read()
            
        # Encrypt the data
        encrypted_data = fernet.encrypt(db_data)
        
        # Write the encrypted data to target path
        with open(target_path, 'wb') as file:
            # Store salt at the beginning (16 bytes)
            file.write(salt)
            file.write(encrypted_data)
        
        logging.info("Database successfully encrypted (path masked for security)")
        return True
        
    except Exception as e:
        logging.error(f"Error encrypting database: {str(e)}")
        return False

def re_encrypt_database():
    """Re-encrypt the temporary database back to the original encrypted database."""
    global _original_db_path, _temp_db_path, _db_password, _re_encryption_completed
    
    # Prevent duplicate re-encryptions
    if _re_encryption_completed:
        logging.info("Re-encryption already completed, skipping duplicate call.")
        return
    
    logging.info("=" * 60)
    logging.info("RE-ENCRYPTION PROCESS STARTED")
    logging.info(f"Original DB: {mask_path(_original_db_path)}")
    logging.info(f"Temp DB: {mask_path(_temp_db_path)}")
    logging.info(f"Password set: {_db_password is not None}")
    logging.info("=" * 60)
    
    if not _original_db_path or not _temp_db_path or not _db_password:
        logging.error("Missing required variables for re-encryption. Cannot proceed.")
        logging.error(f"Original DB: {mask_path(_original_db_path)}")
        logging.error(f"Temp DB: {mask_path(_temp_db_path)}")
        logging.error(f"Password set: {_db_password is not None}")
        return
    
    if not os.path.exists(_temp_db_path):
        logging.warning(f"Temporary database not found at {mask_path(_temp_db_path)}. Skipping re-encryption.")
        return
    
    try:
        logging.info("Closing all database connections before re-encryption...")
        # Close all database connections
        try:
            from django.db import connections
            for conn in connections.all():
                conn.close()
            logging.info("All database connections closed.")
        except Exception as e:
            logging.warning(f"Error closing database connections: {e}")
        
        # Wait a bit to ensure all file handles are released
        time.sleep(0.5)
        
        # Verify temp database exists and has content
        temp_db_size = os.path.getsize(_temp_db_path)
        logging.info(f"Temp database size: {temp_db_size} bytes")
        
        logging.info(f"Re-encrypting database from {mask_path(_temp_db_path)} to {mask_path(_original_db_path)}...")
        
        # Create a backup of the original encrypted database before overwriting
        if os.path.exists(_original_db_path):
            backup_path = f"{_original_db_path}.backup"
            shutil.copy2(_original_db_path, backup_path)
            logging.info(f"Backup of encrypted database created (path masked)")
        
        # Encrypt the temporary database directly to the original location
        temp_encrypted_path = f"{_temp_db_path}.enc"
        if encrypt_to_file(_temp_db_path, temp_encrypted_path, _db_password):
            # Replace the original encrypted database with the new one
            if os.path.exists(_original_db_path):
                os.remove(_original_db_path)
            shutil.move(temp_encrypted_path, _original_db_path)
            encrypted_size = os.path.getsize(_original_db_path)
            logging.info(f"Database successfully re-encrypted (size: {encrypted_size} bytes)")
            _re_encryption_completed = True  # Mark as completed to prevent duplicates
            logging.info("=" * 60)
            logging.info("RE-ENCRYPTION PROCESS COMPLETED SUCCESSFULLY")
            logging.info("=" * 60)
        else:
            logging.error("=" * 60)
            logging.error("FAILED TO RE-ENCRYPT DATABASE. CHANGES MAY BE LOST!")
            logging.error("=" * 60)
            
    except Exception as e:
        logging.error("=" * 60)
        logging.error(f"CRITICAL ERROR during database re-encryption: {str(e)}", exc_info=True)
        logging.error("=" * 60)

def signal_handler(signum, frame):
    """Handle shutdown signals."""
    logging.info(f"Received signal {signum}. Shutting down gracefully...")
    re_encrypt_database()
    sys.exit(0)

# Windows console handler (will be registered in main after paths are set)
_console_handler_registered = False

def register_windows_console_handler():
    """Register Windows console close handler."""
    global _console_handler_registered
    if _console_handler_registered:
        return
    
    if sys.platform == 'win32':
        try:
            import ctypes
            from ctypes import wintypes
            
            kernel32 = ctypes.windll.kernel32
            
            # Handler for console close event (Windows only)
            def console_handler(dwCtrlType):
                if dwCtrlType == 2:  # CTRL_CLOSE_EVENT
                    logging.info("Console close event detected. Shutting down gracefully...")
                    re_encrypt_database()
                    return True  # Signal handled
                return False  # Let default handler handle other events
            
            # Register the handler
            handler = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)(console_handler)
            kernel32.SetConsoleCtrlHandler(handler, True)
            _console_handler_registered = True
            logging.info("Windows console handler registered.")
        except Exception as e:
            logging.warning(f"Could not register Windows console handler: {e}")

def _pause_on_exit(message: str | None = None, seconds: int = 30):
    """Keep the console visible when the frozen EXE fails."""
    if message:
        print(message)
    if not getattr(sys, 'frozen', False):
        return
    print(f"\nWindow will stay open for {seconds} seconds (or press Ctrl+C)...")
    print("Also check app.log next to SkyhighGym.exe for details.")
    try:
        time.sleep(seconds)
    except KeyboardInterrupt:
        pass


def _port_is_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with closing(socket.create_connection((host, port), timeout=timeout)):
            return True
    except OSError:
        return False


def _wait_for_port(host: str, port: int, timeout: float = 60.0) -> bool:
    """Block until TCP port accepts connections (or timeout)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _port_is_open(host, port):
            return True
        time.sleep(0.15)
    return False


def _open_app_browser(hostname: str, port: int) -> None:
    """Open the login URL once the local server should already be listening."""
    url = f'http://{hostname}:{port}/'
    logging.info(f"Opening browser to {url}")
    try:
        chrome_paths = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        ]
        chrome_path = next((p for p in chrome_paths if os.path.exists(p)), None)
        if chrome_path:
            import subprocess
            subprocess.Popen([chrome_path, '--new-window', url])
        else:
            webbrowser.open(url)
        logging.info("Web browser opened.")
    except Exception as e:
        logging.error(f"Failed to open browser: {e}. Falling back to webbrowser.open.")
        try:
            webbrowser.open(url)
        except Exception as e2:
            logging.error(f"Fallback browser open failed: {e2}")


def main():
    global _original_db_path, _temp_db_path, _db_password, _re_encryption_completed
    
    # Reset re-encryption flag for new session
    _re_encryption_completed = False
    
    is_frozen = getattr(sys, 'frozen', False)
    
    if is_frozen:
        # For frozen executable:
        # - base_path is the _internal directory (where bundled files are)
        # - exe_dir is where the .exe file is located (where db.sqlite3 should be)
        base_path = getattr(sys, '_MEIPASS', os.path.dirname(sys.executable))  # type: ignore
        exe_dir = os.path.dirname(sys.executable)
        db_path = os.path.join(exe_dir, 'db.sqlite3')  # Database in same folder as .exe
    else:
        # For development: everything in project root
        base_path = os.path.dirname(os.path.abspath(__file__))
        db_path = os.path.join(base_path, 'db.sqlite3')
    
    _original_db_path = db_path
    # Persist the resolved database path so Django always points to the writable copy
    os.environ['APP_DB_PATH'] = db_path
    logging.info(f"APP_DB_PATH configured (path masked for security)")

    # Set DEBUG to False if running as a frozen executable
    if is_frozen:
        os.environ['DEBUG'] = 'False'
        logging.info("Running as a frozen executable. DEBUG environment variable set to 'False'.")
        try:
            # Safety check: If a temp database exists from a previous run (abnormal shutdown),
            # check if it's newer than the encrypted database and re-encrypt it first
            if is_frozen:
                temp_dir = os.path.join(exe_dir, 'tmp')
            else:
                temp_dir = os.path.join(base_path, 'tmp')
            leftover_temp_db = os.path.join(temp_dir, 'temp_db.sqlite3')
            
            if os.path.exists(leftover_temp_db) and os.path.exists(db_path):
                temp_mtime = os.path.getmtime(leftover_temp_db)
                encrypted_mtime = os.path.getmtime(db_path)
                if temp_mtime > encrypted_mtime + 1:  # 1-second tolerance for filesystem granularity
                    logging.warning("Found leftover temp database that's newer than encrypted database!")
                    logging.warning("This suggests the previous session didn't shut down cleanly.")
                    logging.info("Re-encrypting temp database to preserve changes...")
                    password = get_embedded_password()
                    # Create encrypted version in temp location first
                    temp_encrypted = f"{leftover_temp_db}.enc"
                    if encrypt_to_file(leftover_temp_db, temp_encrypted, password):
                        # Backup old encrypted database
                        backup_path = f"{db_path}.backup"
                        if os.path.exists(db_path):
                            shutil.copy2(db_path, backup_path)
                            logging.info("Backed up old encrypted database (path masked)")
                        # Replace with new encrypted version
                        if os.path.exists(db_path):
                            os.remove(db_path)
                        shutil.move(temp_encrypted, db_path)
                        logging.info("Successfully re-encrypted leftover temp database.")
                    else:
                        logging.error("Failed to re-encrypt leftover temp database. Using encrypted version.")
            
            # Check if the database needs to be encrypted
            if os.path.exists(db_path) and not is_encrypted(db_path):
                logging.info("Database is not encrypted. Encrypting...")
                password = get_embedded_password()
                encrypt_database(db_path, password, backup=True)
                logging.info("Database encrypted successfully.")
                show_message_gui("Database Encrypted", "Your database has been encrypted successfully.")
            # If database is encrypted, we need to decrypt it to a temp file for Django to use
            if os.path.exists(db_path) and is_encrypted(db_path):
                logging.info("Database is encrypted. Decrypting to temporary file...")
                password = get_embedded_password()
                _db_password = password  # Store for cleanup
                # Create temp directory for decrypted DB in exe_dir (persistent location), NOT in _internal
                # Using exe_dir ensures the temp file persists and can be re-encrypted on shutdown
                if is_frozen:
                    temp_dir = os.path.join(exe_dir, 'tmp')
                else:
                    temp_dir = os.path.join(base_path, 'tmp')
                os.makedirs(temp_dir, exist_ok=True)
                # Decrypt to temp file
                temp_db_path = os.path.join(temp_dir, 'temp_db.sqlite3')
                _temp_db_path = temp_db_path  # Store for cleanup
                logging.info(f"Temp database will be created (path masked for security)")
                if decrypt_database(db_path, password, temp_db_path):
                    logging.info(f"Database decrypted successfully to temporary file (path masked)")
                    os.environ['TEMP_DB_PATH'] = temp_db_path
                    # Register cleanup function to re-encrypt on exit
                    atexit.register(re_encrypt_database)
                    # Register signal handlers for graceful shutdown
                    signal.signal(signal.SIGINT, signal_handler)
                    signal.signal(signal.SIGTERM, signal_handler)
                    # Register Windows console handler
                    register_windows_console_handler()
                else:
                    logging.error("Failed to decrypt database. Incorrect password or corrupted file.")
                    show_message_gui("Error", "Failed to decrypt database. Please check your password and try again.")
                    _pause_on_exit("Error: Failed to decrypt database.")
                    return
        except Exception as e:
            logging.error(f"Error handling database encryption: {str(e)}")
            # Continue without encryption if there's an error

    # Crucial: Set DJANGO_SETTINGS_MODULE early, especially for frozen apps
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')

    if is_frozen:
        logging.info(f"Application is running as a frozen executable. Base path: {base_path}")
        # Add the executable's directory to sys.path so bundled modules can be found
        if base_path not in sys.path:
            sys.path.insert(0, base_path)
        
        # Set the current working directory to the script's directory
        os.chdir(base_path)
        logging.info(f"Current working directory set to: {os.getcwd()}")
        logging.info(f"Python path: {sys.path}")

    # Now that paths and env vars are set, import Django's management utility
    try:
        from django.core.management import execute_from_command_line
        from django.conf import settings  # Try importing settings to see if it loads
        logging.info(f"Successfully imported Django utilities. DJANGO_SETTINGS_MODULE: {os.environ.get('DJANGO_SETTINGS_MODULE')}")
        logging.info(f"Django settings loaded. DEBUG={settings.DEBUG}")

    except ImportError as e:
        logging.error(f"Failed to import Django modules: {e}")
        logging.error("This might be due to DJANGO_SETTINGS_MODULE not being set correctly or issues with sys.path.")
        if is_frozen:
            _pause_on_exit(f"Error: Failed to import Django modules: {e}. Check app.log for details.")
        sys.exit(1)
    except Exception as e:
        logging.error(f"An error occurred during Django setup: {e}")
        # This could catch errors within settings.py if it's found but has issues
        if is_frozen:
            _pause_on_exit(f"Error: An error occurred during Django setup: {e}. Check app.log for details.")
        sys.exit(1)


    if not os.path.exists(db_path):
        logging.warning(f"Database file not found (path masked for security). The application will not start.")
        if is_frozen:
            _pause_on_exit(
                "Error: Database file (db.sqlite3) not found next to SkyhighGym.exe.\n"
                "Run the full dist/SkyhighGym folder, not the .exe alone."
            )
        else:
            print("Error: Database file not found in the application directory. Please ensure it exists.")
        sys.exit(1)
    else:
        logging.info(f"Database file found (path masked for security).")

    # Apply DB migrations (dev + EXE). EXE clients need this when updating builds
    # that add tables (e.g. WhatsApp daily job / birthday log).
    try:
        logging.info("Attempting to run migrations...")
        if not is_frozen:
            execute_from_command_line([sys.argv[0], 'makemigrations', '--noinput'])
        execute_from_command_line([sys.argv[0], 'migrate', '--noinput'])
        logging.info("Migrations completed.")
    except Exception as e:
        logging.error(f"Error running migrations: {e}")

    # NOTE: Do NOT call django.setup() here before the WSGI server starts.
    # A failed/partial setup leaves apps.loading=True and the next setup()
    # raises RuntimeError: populate() isn't reentrant (EXE fails to bind :8000).

    server_port = 8000
    local_hostname = getattr(settings, "GYM_HOSTNAME", os.environ.get("GYM_HOSTNAME", "skyhighgym"))
    open_browser = not bool(os.environ.get('_PYIBoot_SPLASH_PID'))

    if is_frozen:
        logging.info(f"Starting Django WSGI server on 127.0.0.1:{server_port} for EXE...")
        try:
            # Import the WSGI application directly instead of using runserver
            from gym_manager.wsgi import application
            from wsgiref.simple_server import make_server
            
            logging.info("WSGI application loaded successfully")
            
            # Now that WSGI is loaded, Django is fully initialized - clear all sessions
            # This ensures OTP login is required on every app startup
            try:
                from django.contrib.sessions.models import Session
                deleted_count, _ = Session.objects.all().delete()
                logging.info(f"Cleared {deleted_count} session(s) to require OTP login on every app startup")
            except Exception as e:
                logging.warning(f"Could not clear sessions on startup: {e}")
                import traceback
                logging.warning(traceback.format_exc())

            # In-app daily CRM reminders (after Django is fully ready)
            try:
                from crm.utils.notify import maybe_run_daily_task_reminders
                reminder_result = maybe_run_daily_task_reminders()
                logging.info(f"CRM daily reminders check: {reminder_result.get('reason') or reminder_result}")
            except Exception as e:
                logging.warning(f"CRM daily reminders check skipped: {e}")

            # WhatsApp expiry + birthday (packed in EXE — no Task Scheduler)
            try:
                from members.utils.whatsapp_jobs import (
                    maybe_run_whatsapp_daily,
                    start_whatsapp_daily_scheduler,
                )
                wa_result = maybe_run_whatsapp_daily()
                logging.info(
                    f"WhatsApp daily job: {wa_result.get('reason') or wa_result}"
                )
                start_whatsapp_daily_scheduler(interval_seconds=3600)
            except Exception as e:
                logging.warning(f"WhatsApp daily job skipped: {e}")

            try:
                from members.utils.member_notify import maybe_run_member_sms_daily
                sms_result = maybe_run_member_sms_daily()
                logging.info(f"Member SMS daily: {sms_result.get('reason') or sms_result}")
            except Exception as e:
                logging.warning(f"Member SMS daily skipped: {e}")
            
            # Create and start the WSGI server
            try:
                with make_server('127.0.0.1', server_port, application) as httpd:
                    logging.info(f"Serving on http://127.0.0.1:{server_port}")
                    print(f"Server running at http://127.0.0.1:{server_port}/")
                    print("Press Ctrl+C to stop the server.")
                    # Open browser only after the port is bound (avoids Chrome "refused to connect")
                    if open_browser:
                        if _wait_for_port('127.0.0.1', server_port, timeout=10):
                            _open_app_browser(local_hostname, server_port)
                        else:
                            logging.warning(
                                f"Port {server_port} not confirmed open; opening browser anyway."
                            )
                            _open_app_browser(local_hostname, server_port)
                    try:
                        httpd.serve_forever()
                    except KeyboardInterrupt:
                        logging.info("Server stopped by user (Ctrl+C)")
                    except Exception as e:
                        logging.error(f"Server error: {e}", exc_info=True)
                    finally:
                        # Ensure re-encryption happens when server stops
                        logging.info("Server shutting down, initiating database re-encryption...")
                        re_encrypt_database()
            except Exception as e:
                logging.error(f"Error in server setup: {e}", exc_info=True)
            finally:
                # Final safety net - ensure re-encryption happens even if something goes wrong
                logging.info("Final cleanup: ensuring database re-encryption...")
                re_encrypt_database()
        except Exception as e:
            logging.error(f"Error starting server in EXE mode: {e}", exc_info=True)
            _pause_on_exit(f"Error: Failed to start server: {e}. Check app.log for details.")
            sys.exit(1)
    else:  # Not frozen (local development)
        # Safe here: local source tree has members/crm packages on disk.
        try:
            import django
            if not django.apps.apps.ready:
                django.setup()
            from crm.utils.notify import maybe_run_daily_task_reminders
            reminder_result = maybe_run_daily_task_reminders()
            logging.info(f"CRM daily reminders check: {reminder_result.get('reason') or reminder_result}")
            from members.utils.whatsapp_jobs import (
                maybe_run_whatsapp_daily,
                start_whatsapp_daily_scheduler,
            )
            wa_result = maybe_run_whatsapp_daily()
            logging.info(f"WhatsApp daily job: {wa_result.get('reason') or wa_result}")
            start_whatsapp_daily_scheduler(interval_seconds=3600)
            from members.utils.member_notify import maybe_run_member_sms_daily
            sms_result = maybe_run_member_sms_daily()
            logging.info(f"Member SMS daily: {sms_result.get('reason') or sms_result}")
        except Exception as e:
            logging.warning(f"CRM/WhatsApp daily jobs skipped: {e}")

        # Determine if a specific Django management command was provided by the user.
        # A command is assumed if sys.argv[1] exists and doesn't start with '-' (i.e., isn't an option).
        management_command_specified = len(sys.argv) > 1 and not sys.argv[1].startswith('-')

        if management_command_specified:
            # User has specified a Django management command (e.g., runserver, runserver_plus, shell).
            actual_command_args = sys.argv
            log_command = ' '.join(actual_command_args[1:]) if len(actual_command_args) > 1 else "(no command specified)"
            logging.info(f"Local Dev: Executing Django command: {log_command}")
        else:
            # Default to 'runserver' (HTTP) if no specific command is given after 'run_app.py'.
            # For local development, 0.0.0.0 allows access from other devices on the network.
            logging.info(f"Local Dev: No explicit command. Defaulting to 'runserver' (HTTP) on 0.0.0.0:{server_port}...")
            actual_command_args = [sys.argv[0], 'runserver', f'0.0.0.0:{server_port}', '--noreload']
            # Wait for runserver to bind, then open browser (same UX as EXE)
            if open_browser:
                import threading

                def _open_when_ready():
                    if _wait_for_port('127.0.0.1', server_port, timeout=60):
                        _open_app_browser(local_hostname, server_port)
                    else:
                        logging.warning('Timed out waiting for local runserver; browser not opened.')

                threading.Thread(target=_open_when_ready, daemon=True).start()
        
        try:
            execute_from_command_line(actual_command_args)
        except Exception as e:
            # Log the error. Django's execute_from_command_line usually prints errors to stderr.
            logging.error(f"Error executing command in local development mode: {e}", exc_info=True)
            # For local development, it's often better to let Django's error reporting be the primary source
            sys.exit(1)

if __name__ == "__main__":
    if getattr(sys, 'frozen', False) and os.environ.get('_PYIBoot_SPLASH_PID'):
        logging.info("PyInstaller splash process detected. Exiting.")
        sys.exit(0)
    else:
        # Setup file logging for the frozen application
        if getattr(sys, 'frozen', False):
            log_dir = os.path.dirname(sys.executable)
            log_file_path = os.path.join(log_dir, 'app.log')
            # Remove existing handlers
            for handler in logging.root.handlers[:]:
                logging.root.removeHandler(handler)
            # Add new file handler
            file_handler = logging.FileHandler(log_file_path)
            file_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
            logging.getLogger().addHandler(file_handler)
            logging.getLogger().setLevel(logging.INFO)
            # Also keep console output for immediate feedback if possible
            stream_handler = logging.StreamHandler(sys.stdout)
            stream_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
            logging.getLogger().addHandler(stream_handler)
            print(f"Logging to {log_file_path}")

        try:
            main()
        except SystemExit:
            raise
        except Exception as e:
            logging.error(f"Unhandled startup error: {e}", exc_info=True)
            _pause_on_exit(f"Unhandled error: {e}")
            sys.exit(1)