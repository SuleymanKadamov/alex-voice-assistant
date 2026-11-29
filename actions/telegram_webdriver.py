from __future__ import annotations

import time
import os
from typing import Optional

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.common.exceptions import WebDriverException, NoSuchElementException, TimeoutException
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.service import Service as ChromeService


class TelegramWebDriverAdapter:
    """Lightweight WebDriver adapter for web.telegram.org.

    Best-effort; does NOT collect credentials. Uses existing browser profile when
    possible by not forcing a fresh profile (Chrome options allow specifying
    user-data-dir if desired). If the opened session is not authenticated, it
    reports WEB_SESSION_NOT_AUTHENTICATED.
    """

    def __init__(self, headless: bool = False, user_data_dir: Optional[str] = None, profile_dir: Optional[str] = None):
        self.headless = headless
        self.user_data_dir = user_data_dir
        self.profile_dir = profile_dir
        self.driver = None

    def start(self):
        options = webdriver.ChromeOptions()
        if self.headless:
            options.add_argument("--headless=new")
        # Avoid automation flags that create a fresh ephemeral profile unless user_data_dir provided
        if self.user_data_dir:
            options.add_argument(f"--user-data-dir={self.user_data_dir}")
            if self.profile_dir:
                options.add_argument(f"--profile-directory={self.profile_dir}")
        # Some sites block automated flags; try to keep defaults
        options.add_experimental_option('excludeSwitches', ['enable-automation'])
        options.add_experimental_option('useAutomationExtension', False)
        try:
            service = ChromeService(ChromeDriverManager().install())
            driver = webdriver.Chrome(service=service, options=options)
            self.driver = driver
            driver.set_page_load_timeout(20)
            return True, "driver_started"
        except WebDriverException as e:
            return False, f"webdriver_error:{e}"

    def start_temporary_profile(self, temp_dir: Optional[str] = None) -> tuple[bool, str, dict]:
        """Start Chrome with a temporary automation profile for smoke testing.

        Returns (ok, info, meta) where meta includes chromedriver_version and log_path.
        """
        meta = {}
        try:
            if not temp_dir:
                base = os.path.dirname(os.path.dirname(__file__))
                temp_dir = os.path.join(base, '.selenium_chrome_profile')
            os.makedirs(temp_dir, exist_ok=True)

            options = webdriver.ChromeOptions()
            if self.headless:
                options.add_argument("--headless=new")
            options.add_argument(f"--user-data-dir={temp_dir}")
            options.add_argument("--profile-directory=Default")
            options.add_argument("--start-maximized")
            options.add_experimental_option('excludeSwitches', ['enable-automation'])
            options.add_experimental_option('useAutomationExtension', False)

            # Prepare chromedriver log
            log_path = os.path.join(temp_dir, 'chromedriver.log')
            driver_path = ChromeDriverManager().install()
            meta['chromedriver_path'] = driver_path
            try:
                # try to get chromedriver version
                import subprocess
                out = subprocess.check_output([driver_path, '--version'], text=True, stderr=subprocess.STDOUT)
                meta['chromedriver_version'] = out.strip()
            except Exception:
                meta['chromedriver_version'] = None

            service = ChromeService(executable_path=driver_path, log_path=log_path)
            try:
                driver = webdriver.Chrome(service=service, options=options)
            except WebDriverException as e:
                # capture service log if present
                meta['chrome_launch_error'] = str(e)
                meta['log_path'] = log_path
                return False, f"webdriver_error:{e}", meta

            self.driver = driver
            driver.set_page_load_timeout(20)
            meta['log_path'] = log_path
            return True, 'driver_started_temp_profile', meta
        except Exception as exc:
            return False, f'start_temp_error:{exc}', meta

    def start_with_profile(self, user_data_dir: str, profile_dir: str = "Default") -> tuple[bool, str, dict]:
        """Start Chrome reusing a given user profile (not the system Default unless provided).

        Returns (ok, info, meta) where meta includes chromedriver_path/version and log_path.
        Does not attempt to forcibly close running Chrome; caller should detect running Chrome and avoid calling when locked.
        """
        meta = {}
        try:
            if not user_data_dir:
                return False, 'missing_user_data_dir', meta
            # Do NOT create the user's profile directory; require it to already exist.
            if not os.path.exists(user_data_dir):
                return False, 'user_data_dir_not_found', meta
            # Optionally check the specific profile directory exists
            profile_path = os.path.join(user_data_dir, profile_dir) if profile_dir else user_data_dir
            if not os.path.exists(profile_path):
                return False, 'profile_dir_not_found', meta

            options = webdriver.ChromeOptions()
            if self.headless:
                options.add_argument("--headless=new")
            options.add_argument(f"--user-data-dir={user_data_dir}")
            if profile_dir:
                options.add_argument(f"--profile-directory={profile_dir}")
            options.add_argument("--start-maximized")
            options.add_experimental_option('excludeSwitches', ['enable-automation'])
            options.add_experimental_option('useAutomationExtension', False)

            log_path = os.path.join(user_data_dir, 'chromedriver_profile.log')
            driver_path = ChromeDriverManager().install()
            meta['chromedriver_path'] = driver_path
            try:
                import subprocess
                out = subprocess.check_output([driver_path, '--version'], text=True, stderr=subprocess.STDOUT)
                meta['chromedriver_version'] = out.strip()
            except Exception:
                meta['chromedriver_version'] = None

            service = ChromeService(executable_path=driver_path, log_path=log_path)
            try:
                driver = webdriver.Chrome(service=service, options=options)
            except WebDriverException as e:
                meta['chrome_launch_error'] = str(e)
                meta['log_path'] = log_path
                return False, f'webdriver_error:{e}', meta

            self.driver = driver
            driver.set_page_load_timeout(20)
            meta['log_path'] = log_path
            meta['profile_path'] = user_data_dir
            meta['profile_dir'] = profile_dir
            return True, 'driver_started_profile', meta
        except Exception as exc:
            return False, f'start_profile_error:{exc}', meta

    def stop(self):
        try:
            if self.driver:
                self.driver.quit()
        except Exception:
            pass
        self.driver = None

    def open_telegram_web(self) -> tuple[bool, str]:
        if not self.driver:
            ok, info = self.start()
            if not ok:
                return False, info
        try:
            self.driver.get("https://web.telegram.org/k/")
            time.sleep(2.0)
            return True, "opened"
        except Exception as e:
            return False, str(e)

    def is_authenticated(self) -> tuple[bool, str]:
        """Detect if web.telegram.org session is authenticated (chat UI visible).

        Returns (True, '') if authenticated, otherwise (False, reason).
        """
        if not self.driver:
            return False, "no_driver"
        try:
            # message input area on telegram web is contenteditable div or textarea
            inputs = self.driver.find_elements(By.CSS_SELECTOR, 'div[contenteditable="true"], textarea')
            if inputs:
                return True, "has_message_input"
            # look for login/qr markers
            if "Login" in self.driver.page_source or "QR" in self.driver.page_source:
                return False, "not_authenticated"
            return False, "ui_not_ready"
        except Exception as e:
            return False, f"auth_check_error:{e}"

    def open_chat_by_username(self, username: str) -> tuple[bool, str]:
        if not self.driver:
            ok, info = self.start()
            if not ok:
                return False, info
        try:
            # find search input - try common selectors
            # Telegram web search inputs often have placeholder 'Search' or role 'searchbox'
            search = None
            try:
                search = self.driver.find_element(By.CSS_SELECTOR, 'input[type="search"]')
            except NoSuchElementException:
                try:
                    search = self.driver.find_element(By.CSS_SELECTOR, 'input[placeholder*="Search"]')
                except NoSuchElementException:
                    # fallback: first input element
                    inputs = self.driver.find_elements(By.TAG_NAME, 'input')
                    if inputs:
                        search = inputs[0]

            if not search:
                return False, "search_input_not_found"

            search.clear()
            search.send_keys(username)
            time.sleep(1.2)
            search.send_keys(Keys.ENTER)
            time.sleep(1.2)
            return True, "chat_opened"
        except Exception as e:
            return False, f"open_chat_error:{e}"

    def send_message_and_verify(self, message: str, verify_timeout: float = 5.0) -> tuple[bool, str, dict]:
        """Type message in current chat and verify via DOM that message appears."""
        if not self.driver:
            return False, "no_driver", {}
        try:
            # find message input
            try:
                input_el = self.driver.find_element(By.CSS_SELECTOR, 'div[contenteditable="true"], textarea')
            except NoSuchElementException:
                return False, "message_box_not_found", {}

            # send message
            input_el.click()
            input_el.send_keys(message)
            input_el.send_keys(Keys.ENTER)
            # wait and verify last message text
            t0 = time.time()
            while time.time() - t0 < verify_timeout:
                try:
                    # messages often have elements with class 'message' or similar. We'll look for text nodes containing message.
                    page = self.driver.page_source
                    if message in page:
                        return True, "message_dom_verified", {"method": "dom_search"}
                except Exception:
                    pass
                time.sleep(0.5)
            return False, "message_not_found_in_dom", {}
        except Exception as e:
            return False, f"send_error:{e}", {}
