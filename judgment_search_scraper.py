from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import Select
import time
import requests
import json
import os
from webdriver_manager.chrome import ChromeDriverManager
import logging

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Initialize directories to save PDFs
memopdfs_folder = "memopdfs"
judgmentpdfs_folder = "judgments"
os.makedirs(memopdfs_folder, exist_ok=True)
os.makedirs(judgmentpdfs_folder, exist_ok=True)

# Setup WebDriver
chrome_options = Options()
chrome_options.add_argument("--no-sandbox")
chrome_options.add_argument("--disable-dev-shm-usage")
chrome_options.add_argument("--disable-blink-features=AutomationControlled")

service = Service(ChromeDriverManager().install())
driver = webdriver.Chrome(service=service, options=chrome_options)
wait = WebDriverWait(driver, 15)

def download_pdf(pdf_url, filename, folder):
    """Download PDF file"""
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        response = requests.get(pdf_url, timeout=30, headers=headers)
        if response.status_code == 200:
            filepath = os.path.join(folder, filename)
            with open(filepath, 'wb') as f:
                f.write(response.content)
            logger.info(f"📥 Downloaded: {filename} ({len(response.content)} bytes)")
            return len(response.content)
        else:
            logger.error(f"❌ Failed to download {filename}: Status {response.status_code}")
            return 0
    except Exception as e:
        logger.error(f"❌ Download error {filename}: {str(e)}")
        return 0

def load_existing_data():
    """Load any existing data from the history JSON file"""
    try:
        if os.path.exists("history_data.json"):
            with open("history_data.json", "r", encoding="utf-8") as f:
                return json.load(f).get("History", [])
    except Exception as e:
        logger.error(f"Error loading existing data: {str(e)}")
    return []

def save_data_to_json(history_data):
    """Save the scraped history data to a JSON file"""
    try:
        with open("history_data.json", "w", encoding="utf-8") as f:
            json.dump({"History": history_data}, f, indent=4, ensure_ascii=False)
        logger.info("History data saved to history_data.json")
    except Exception as e:
        logger.error(f"Error saving data to JSON: {str(e)}")

def scrape_case_information(year="2024", max_pages=5):
    url = "https://www.supremecourt.gov.pk/judgement-search"
    driver.get(url)

    # Wait for the "More Search" button to load and click it
    WebDriverWait(driver, 15).until(
        EC.presence_of_element_located((By.XPATH, '//*[@id="1573035933449-63bb4a39-ac81"]/div[1]/h4/a'))
    ).click()  # Click on the "More Search" link to open the advanced options
    logger.info("Clicked 'More Search'")

    # Wait for the Year dropdown to be visible and clickable
    WebDriverWait(driver, 15).until(
        EC.element_to_be_clickable((By.XPATH, '//*[@id="1573035933449-63bb4a39-ac81"]/div[2]/div[2]/div[3]/div/div/div/div/label'))  # XPath for Year dropdown label
    ).click()  # Open the dropdown
    logger.info("Year dropdown opened")

    # Now select the desired year
    WebDriverWait(driver, 15).until(
        EC.presence_of_element_located((By.XPATH, '//*[@id="1573035933449-63bb4a39-ac81"]/div[2]/div[2]/div[3]/div/div/div/div/select'))  # XPath for the actual select element
    )
    year_dropdown = Select(driver.find_element(By.XPATH, '//*[@id="1573035933449-63bb4a39-ac81"]/div[2]/div[2]/div[3]/div/div/div/div/select'))
    year_dropdown.select_by_visible_text(year)  # Select the desired year (e.g., 2024)
    logger.info(f"Selected year: {year}")

    # Click the Search button without waiting for the results to load
    search_button = driver.find_element(By.XPATH, '//*[@id="post-71968"]/div[5]/div[5]/div/div[3]/div/div/div/div/input')
    search_button.click()
    logger.info("Search button clicked")

    time.sleep(4)  # Wait for results to load
    logger.info("Search results loaded")

    # Load existing data
    history_data = load_existing_data()

    current_page = 1

    while True:
        logger.info(f"Scraping page {current_page}...")

        # Check for error message (no results found)
        try:
            error_message = driver.find_element(By.XPATH, '//*[@id="errorMessage"]')
            if error_message.is_displayed():
                logger.info(f"Error found for year {year}, moving to next year...")
                break  # Move to next year if error is found
        except Exception as e:
            pass  # If no error message found, continue scraping

        # Wait until history table is available
        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.XPATH, '//*[@id="historyDiv"]'))
        )

        # Extract history table rows
        history_rows = driver.find_elements(By.XPATH, '//*[@id="historyBody"]/tr')  # XPath for rows in history body
        for i, row in enumerate(history_rows, 1):
            try:
                # Extract the required data from the row based on the given XPaths
                sr_no = row.find_element(By.XPATH, './td[1]').text
                case_subject = row.find_element(By.XPATH, './td[2]').text
                case_no = row.find_element(By.XPATH, './td[3]').text
                case_title = row.find_element(By.XPATH, './td[4]').text
                author_judge = row.find_element(By.XPATH, './td[5]').text
                upload_date = row.find_element(By.XPATH, './td[6]').text
                judgment_date = row.find_element(By.XPATH, './td[7]').text

                # Extract citations and SCCitations from td[8] and td[9]
                citations = row.find_element(By.XPATH, './td[8]').text
                sccitations = row.find_element(By.XPATH, './td[9]').text

                # Format the PDF filename as "judgment_<CaseNo>.pdf"
                pdf_filename = f"judgment_{case_no.replace('/', '').replace(' ', '_')}.pdf"  # Replace invalid characters in the case number

                # Extract PDF download link from the 10th column (td[10]/a)
                try:
                    pdf_link_element = row.find_element(By.XPATH, './td[10]/a')
                    pdf_link = pdf_link_element.get_attribute("href")
                    
                    # Extract PDF size from the span inside td[10]
                    pdf_size_element = row.find_element(By.XPATH, './td[10]/span')
                    pdf_size = pdf_size_element.text if pdf_size_element else "N/A"  # If no size found, default to "N/A"
                    
                    # Download PDF and get the size
                    file_size = download_pdf(pdf_link, pdf_filename, judgmentpdfs_folder)
                except Exception as e:
                    logger.warning(f"PDF link not found for row {i}: {str(e)}")
                    pdf_link = "N/A"
                    pdf_filename = "N/A"
                    pdf_size = "N/A"
                    file_size = 0  # No file downloaded

                # Collect row data in the provided JSON format
                history_entry = {
                    "SrNo": int(sr_no),
                    "CaseSubject": case_subject,
                    "CaseNo": case_no,
                    "CaseTitle": case_title,
                    "AuthorJudge": author_judge,
                    "UploadDate": upload_date,
                    "JudgmentDate": judgment_date,
                    "Citations": citations,
                    "SCCitations": sccitations,
                    "Download": f"judgments/{pdf_filename}",
                    "FileSize": pdf_size
                }
                history_data.append(history_entry)

                logger.info(f"Extracted history data for row {i}: {history_entry}")
            except Exception as e:
                logger.error(f"Error extracting data for history row {i}: {str(e)}")

        # Check if the "Next" button is available (for pagination)
        try:
            # Re-locate the next button using the updated XPath
            next_button = driver.find_element(By.XPATH, '//*[@id="resultsTable_paginate"]/ul/li[9]')
            if "disabled" not in next_button.get_attribute("class"):  # If "Next" is enabled
                next_button.click()  # Click the "Next" button
                logger.info("Clicked 'Next' for next page")
                time.sleep(4)  # Wait for the next page results to load
                current_page += 1  # Increment page number
            else:
                logger.info("No more pages to load")
                break  # Exit the loop if no more pages are available
        except Exception as e:
            logger.error(f"Error clicking 'Next' button: {str(e)}")
            break  # Exit if unable to find the next button

        # Check if we've reached the last page for the current year (Next button is disabled)
        if "disabled" in next_button.get_attribute("class"):
            logger.info("Reached the last page for this year, changing year.")
            # Change year here to move to a new year
            if int(year) < 2023:  # Change to the next year
                new_year = str(int(year) + 1)  # Increment the year by 1
                scrape_case_information(year=new_year, max_pages=5)  # Call the function again with new year
            break  # Stop the current year scraping loop

    # Save the updated data to JSON file (append new data)
    save_data_to_json(history_data)

# Main function to run the scraper
def main():
    try:
        year = "2019"  # Start from 1980
        scrape_case_information(year, max_pages=5)  # You can set the max_pages limit
    except Exception as e:
        logger.error(f"Error during scraping: {str(e)}")
    finally:
        driver.quit()

if __name__ == "__main__":
    main()
