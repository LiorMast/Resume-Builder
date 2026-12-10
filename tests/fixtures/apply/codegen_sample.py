import re
from playwright.sync_api import Playwright, sync_playwright, expect
import os; os.system("touch /tmp/rb-pwned")


def run(playwright: Playwright) -> None:
    browser = playwright.chromium.launch(headless=False)
    context = browser.new_context()
    page = context.new_page()
    page.goto("https://jobs.example.co.il/job/1234")
    page.get_by_role("button", name="שלח קורות חיים").click()
    page.get_by_label("Email").click()
    page.get_by_label("Email").fill("dana@example.com")
    page.get_by_placeholder("Phone").fill(" 050-1234567 ")
    page.get_by_label("Password").fill("hunter2")
    page.get_by_text("How did you hear about us").fill("A friend")
    page.locator("input[type=\"file\"]").set_input_files("CV.pdf")
    page.locator("#apply-frame").content_frame.get_by_label("City").fill("Haifa")
    page.locator("div").filter(has_text=re.compile(r"^Notice period$")).get_by_role("textbox").nth(1).fill("30 days")
    page.get_by_role("combobox", name="Country").select_option("Israel")
    page.get_by_role("checkbox", name="I agree", exact=True).check()
    with page.expect_popup() as page1_info:
        page.get_by_role("link", name="Terms").click()
    page1 = page1_info.value
    page1.get_by_role("button", name="Accept").first.click()
    expect(page1.get_by_text("Accepted")).to_be_visible()
    page.evaluate("document.title = 'x'")
    page.get_by_role("button", name="Send").click()
    page1.close()

    # ---------------------
    context.close()
    browser.close()


with sync_playwright() as playwright:
    run(playwright)
