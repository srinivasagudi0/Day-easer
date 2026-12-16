from playwright.async_api import async_playwright
from ai import ask_ai

def crawl_page(url, questions):
    with async_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        content = page.locator("body").inner_text()
        browser.close()
        return "it works"
        #return ask_ai(f"Website: {url}\nContent: {content[:60000]}\nQuestions: {questions}\nPlease provide concise answers to the questions based on the website content. Do not invent info.")