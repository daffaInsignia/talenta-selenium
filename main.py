import sys
import time
from os import environ
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

PROJECT_DIR = Path(__file__).resolve().parent
PROFILE_DIR = PROJECT_DIR / "chrome-profile"
SCREENSHOT_DIR = PROJECT_DIR / "screenshots"
CHROMEDRIVER_LOG = PROJECT_DIR / "chromedriver.log"

TALENTA_URL = "https://hr.talenta.co/live-attendance"
TALENTA_HOST = "hr.talenta.co"
TALENTA_ORIGIN = f"https://{TALENTA_HOST}"
LOCATION_FAILED_TEXT = "Location detection failed"
WAIT_TIMEOUT = 20
MANUAL_LOGIN_TIMEOUT = 300

EMAIL_FIELD = (By.ID, "user_email")
PASSWORD_FIELD = (By.ID, "user_password")
SIGNIN_BUTTON = (By.ID, "new-signin-button")
CLOCK_BUTTON_XPATH = "//button[normalize-space()='{text}']"
ANY_CLOCK_BUTTON = (By.XPATH, "//button[normalize-space()='Clock In' or normalize-space()='Clock Out']")

HEADLESS_ARGS = [
    "--headless=new",
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--disable-gpu",
    "--disable-extensions",
    "--remote-debugging-pipe",
    "--window-size=1920,1080",
]


class SessionExpiredError(Exception):
    """Talenta session is gone and login is blocked by captcha; needs `python main.py login`."""


def load_config() -> dict[str, str]:
    load_dotenv(PROJECT_DIR / ".env")
    config: dict[str, str] = {}
    for key in ("TALENTA_EMAIL", "TALENTA_PASSWORD"):
        val = environ.get(key, "")
        if not val:
            print(f"Error: {key} harus diisi di .env")
            sys.exit(1)
        config[key] = val
    config["LATITUDE"] = environ.get("LATITUDE", "")
    config["LONGITUDE"] = environ.get("LONGITUDE", "")
    return config


def is_headless() -> bool:
    return environ.get("HEADLESS", "").lower() in ("1", "true", "yes")


def create_driver(headless: bool) -> webdriver.Chrome:
    """Chrome with a persistent profile so the Talenta session survives between runs."""
    options = Options()
    options.add_argument(f"--user-data-dir={PROFILE_DIR}")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("prefs", {
        "credentials_enable_service": False,
        "profile.password_manager_enabled": False,
    })
    if headless:
        for arg in HEADLESS_ARGS:
            options.add_argument(arg)
    else:
        options.add_argument("--start-maximized")

    service = Service(log_output=str(CHROMEDRIVER_LOG))
    driver = webdriver.Chrome(service=service, options=options)
    driver.execute_cdp_cmd(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"},
    )
    if headless:
        # Keep the real Chrome version so the UA matches the one used during manual login.
        user_agent = driver.execute_script("return navigator.userAgent").replace("HeadlessChrome", "Chrome")
        driver.execute_cdp_cmd("Network.setUserAgentOverride", {"userAgent": user_agent})
    return driver


def set_geolocation(driver: webdriver.Chrome, lat: str, lng: str) -> None:
    """Always allow location for Talenta; override coordinates when LATITUDE/LONGITUDE are set."""
    driver.execute_cdp_cmd("Browser.grantPermissions", {
        "origin": TALENTA_ORIGIN,
        "permissions": ["geolocation"],
    })
    if not lat or not lng:
        print("[geo] LATITUDE/LONGITUDE kosong, pakai lokasi asli device (sering gagal di headless)", flush=True)
        return
    driver.execute_cdp_cmd("Emulation.setGeolocationOverride", {
        "latitude": float(lat),
        "longitude": float(lng),
        "accuracy": 100,
    })
    print(f"[geo] Location set to {lat}, {lng}", flush=True)


def dismiss_popups(driver: webdriver.Chrome) -> None:
    time.sleep(2)
    close_selectors = [
        (By.CSS_SELECTOR, "button.close"),
        (By.CSS_SELECTOR, "[aria-label='Close']"),
        (By.CSS_SELECTOR, "button[data-dismiss='modal']"),
        (By.CSS_SELECTOR, "button[data-bs-dismiss='modal']"),
        (By.XPATH, "//button[contains(text(), '×')]"),
        (By.XPATH, "//span[contains(text(), '×')]/.."),
    ]
    for by, selector in close_selectors:
        try:
            for el in driver.find_elements(by, selector):
                if el.is_displayed():
                    driver.execute_script("arguments[0].click();", el)
                    time.sleep(0.5)
        except Exception:
            continue
    try:
        driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
        time.sleep(1)
    except Exception:
        pass


def fill_credentials(driver: webdriver.Chrome, email: str, password: str) -> None:
    wait = WebDriverWait(driver, WAIT_TIMEOUT)
    email_field = wait.until(EC.presence_of_element_located(EMAIL_FIELD))
    email_field.clear()
    email_field.send_keys(email)
    password_field = wait.until(EC.presence_of_element_located(PASSWORD_FIELD))
    password_field.clear()
    password_field.send_keys(password)


def wait_for_attendance_or_login(driver: webdriver.Chrome) -> WebElement:
    """Returns whichever shows up first: a clock button (logged in) or the email field (logged out)."""
    return WebDriverWait(driver, WAIT_TIMEOUT).until(
        EC.any_of(
            EC.presence_of_element_located(ANY_CLOCK_BUTTON),
            EC.presence_of_element_located(EMAIL_FIELD),
        )
    )


def is_on_talenta(driver: webdriver.Chrome) -> bool:
    return urlparse(driver.current_url).hostname == TALENTA_HOST


def ensure_logged_in(driver: webdriver.Chrome, email: str, password: str) -> None:
    print("[login] Opening Talenta...", flush=True)
    driver.get(TALENTA_URL)
    found = wait_for_attendance_or_login(driver)
    if found.tag_name == "button":
        print("[login] Session still valid", flush=True)
        return

    print("[login] Session expired, trying credential login...", flush=True)
    fill_credentials(driver, email, password)
    signin_btn = driver.find_element(*SIGNIN_BUTTON)
    if not signin_btn.is_enabled():
        raise SessionExpiredError(
            "Login diblokir captcha. Jalankan `python main.py login` untuk login manual sekali."
        )
    driver.execute_script("arguments[0].click();", signin_btn)
    try:
        WebDriverWait(driver, 30).until(is_on_talenta)
    except TimeoutException as e:
        raise SessionExpiredError(
            "Login tidak redirect (kemungkinan captcha). Jalankan `python main.py login`."
        ) from e
    print(f"[login] Logged in -> {driver.current_url}", flush=True)


def navigate_to_live_attendance(driver: webdriver.Chrome) -> None:
    if "/live-attendance" not in driver.current_url:
        driver.get(TALENTA_URL)
    WebDriverWait(driver, WAIT_TIMEOUT).until(EC.url_contains("/live-attendance"))
    time.sleep(3)
    dismiss_popups(driver)
    print(f"[nav] Live attendance loaded: {driver.current_url}", flush=True)


def save_screenshot(driver: webdriver.Chrome, name: str) -> None:
    path = SCREENSHOT_DIR / f"{name}.png"
    try:
        driver.save_screenshot(str(path))
        print(f"[screenshot] {path}", flush=True)
    except Exception as e:
        print(f"[screenshot] Failed: {first_line(e)}", flush=True)


def click_clock_button(driver: webdriver.Chrome, action: str) -> bool:
    """Click 'Clock In' or 'Clock Out' button. Returns True if successful."""
    button_text = "Clock In" if action == "clock_in" else "Clock Out"
    try:
        btn = WebDriverWait(driver, WAIT_TIMEOUT).until(
            EC.presence_of_element_located((By.XPATH, CLOCK_BUTTON_XPATH.format(text=button_text)))
        )
    except TimeoutException:
        if LOCATION_FAILED_TEXT in driver.page_source:
            print("[clock] Talenta gagal deteksi lokasi. Isi LATITUDE & LONGITUDE di .env", flush=True)
        else:
            print(f"[clock] Button '{button_text}' not found", flush=True)
        save_screenshot(driver, f"fail_{action}")
        return False

    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
    time.sleep(1)
    driver.execute_script("arguments[0].click();", btn)
    print(f"[clock] Clicked '{button_text}'", flush=True)
    time.sleep(3)
    save_screenshot(driver, f"after_{action}")
    return True


def first_line(e: BaseException) -> str:
    """Selenium messages carry long native stack traces; keep only the useful part."""
    lines = str(e).strip().splitlines()
    return lines[0] if lines else type(e).__name__


def perform_attendance(action: str) -> bool:
    """Full flow: login (reusing session) -> navigate -> click clock button. Returns True if successful."""
    config = load_config()
    SCREENSHOT_DIR.mkdir(exist_ok=True)
    driver = None
    try:
        driver = create_driver(is_headless())
        set_geolocation(driver, config["LATITUDE"], config["LONGITUDE"])
        ensure_logged_in(driver, config["TALENTA_EMAIL"], config["TALENTA_PASSWORD"])
        navigate_to_live_attendance(driver)
        return click_clock_button(driver, action)
    except SessionExpiredError as e:
        print(f"[login] {e}", flush=True)
        return False
    except Exception as e:
        print(f"[error] {type(e).__name__}: {first_line(e)}", flush=True)
        if driver:
            save_screenshot(driver, f"error_{action}")
        return False
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass


def manual_login() -> bool:
    """Open a visible browser, prefill credentials, and let the user solve the captcha once."""
    config = load_config()
    driver = create_driver(headless=False)
    try:
        driver.get(TALENTA_URL)
        if wait_for_attendance_or_login(driver).tag_name == "button":
            print("[login] Sudah login, session masih valid.", flush=True)
            return True
        fill_credentials(driver, config["TALENTA_EMAIL"], config["TALENTA_PASSWORD"])
        print(
            f"[login] Selesaikan captcha lalu klik Sign in di browser "
            f"(menunggu maks {MANUAL_LOGIN_TIMEOUT // 60} menit)...",
            flush=True,
        )
        WebDriverWait(driver, MANUAL_LOGIN_TIMEOUT).until(is_on_talenta)
        driver.get(TALENTA_URL)
        WebDriverWait(driver, WAIT_TIMEOUT).until(EC.presence_of_element_located(ANY_CLOCK_BUTTON))
        print("[login] Berhasil! Session tersimpan di chrome-profile/.", flush=True)
        return True
    except TimeoutException:
        print("[login] Timeout menunggu login manual.", flush=True)
        return False
    finally:
        driver.quit()


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "clock_in"
    if action == "login":
        sys.exit(0 if manual_login() else 1)
    if action not in ("clock_in", "clock_out"):
        print("Usage: python main.py [login|clock_in|clock_out]")
        sys.exit(1)
    sys.exit(0 if perform_attendance(action) else 1)
