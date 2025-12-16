import requests
from bs4 import BeautifulSoup
import pandas as pd
import concurrent.futures
import csv
import time
import re
from urllib.parse import urljoin, urlparse
import os

# Configuration
OUTPUT_FILE = "scraped_news.csv"
MAX_WORKERS = 10  # Number of threads
MAX_PAGES = 100   # Limit pages per site to avoid infinite loops (User can increase)

# Headers to mimic a browser
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Connection": "keep-alive",
}

# Site configurations
SITES = [
    {
        "name": "mehr",
        "start_url": "https://www.mehrnews.com/service/Economy/Banking-Insurance",
        "item_selector": "li.news",
        "title_selector": "h3 a",
        "summary_selector": "p",
        "link_selector": "h3 a",
        "date_selector": "time",
        "body_selector": ".item-body",
        "pagination_type": "query_param",
        "page_param": "page"
    },
    {
        "name": "ecoiran",
        "start_url": "https://ecoiran.com/%D8%A8%D8%AE%D8%B4-%D8%A8%D8%A7%D9%86%DA%A9-%D8%A8%DB%8C%D9%85%D9%87-151",
        "item_selector": "article",
        "title_selector": "h2",
        "summary_selector": "p",
        "link_selector": "a.contentArticle",
        "body_selector": ".article-body", 
        "pagination_type": "next_link",
    },
    {
        "name": "eghtesadnews",
        "start_url": "https://www.eghtesadnews.com/%D8%A8%D8%AE%D8%B4-%D8%A7%D8%AE%D8%A8%D8%A7%D8%B1-%D8%A8%D8%A7%D9%86%DA%A9-%D8%A8%DB%8C%D9%85%D9%87-29",
        "item_selector": ".category-list .views-row",
        "title_selector": ".title a",
        "summary_selector": None,
        "link_selector": ".title a",
        "body_selector": ".innerbody",
        "pagination_type": "next_link",
    },
    {
        "name": "donya",
        "start_url": "https://donya-e-eqtesad.com/%D8%A8%D8%AE%D8%B4-%D8%A8%D8%A7%D9%86%DA%A9-%D8%A8%DB%8C%D9%85%D9%87-16",
        "item_selector": "li.service-special",
        "title_selector": "h2.title a",
        "summary_selector": "div.lead",
        "link_selector": "h2.title a",
        "body_selector": ".article-body",
        "pagination_type": "next_link",
    },
    {
        "name": "bina",
        "start_url": "http://www.bina.ir/",
        "item_selector": ".Items .item",
        "title_selector": "h3 a",
        "summary_selector": None,
        "link_selector": "h3 a",
        "body_selector": ".newsDetail",
        "pagination_type": "query_param",
        "page_param": "page"
    },
    # IRNA is dynamic and requires JS handling, skipped in basic requests scraper or handled as best effort
    {
        "name": "irna",
        "start_url": "https://www.irna.ir/service/economy/bank_insurance",
        "item_selector": "li.news", 
        "title_selector": "h3 a",
        "link_selector": "h3 a",
        "body_selector": ".item-body",
        "pagination_type": "query_param",
        "page_param": "page"
    }
]

def get_full_text(url):
    try:
        # Special handling for Bina redirects (handled by requests, but good to note)
        
        response = requests.get(url, headers=HEADERS, timeout=10, verify=False)
        if response.status_code != 200:
            return ""
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Try specific body selectors first based on URL/Site
        body_text = ""
        
        # Site specific selectors map (if not passed directly)
        site_selectors = {
            "mehrnews.com": ".item-body",
            "ecoiran.com": ".article-body",
            "eghtesadnews.com": ".innerbody",
            "donya-e-eqtesad.com": ".article-body",
            "bina.ir": ".newsDetail",
            "payambina.ir": ".newsDetail", # Redirected Bina
            "irna.ir": ".item-body"
        }
        
        found_selector = False
        for domain, selector in site_selectors.items():
            if domain in url:
                element = soup.select_one(selector)
                if element:
                    for script in element(["script", "style"]):
                        script.extract()
                    body_text = element.get_text(separator="\n").strip()
                    found_selector = True
                    break
        
        # Fallback to general selectors if specific one failed
        if not found_selector or len(body_text) < 50:
            selectors = [".item-body", ".news-body", ".post-content", ".inner-body", ".details", ".body", "article", ".NewsBody", "#news_body", ".newsDetail", ".innerbody", ".article-body"]
            for selector in selectors:
                element = soup.select_one(selector)
                if element:
                    for script in element(["script", "style"]):
                        script.extract()
                    candidate_text = element.get_text(separator="\n").strip()
                    if len(candidate_text) > len(body_text):
                        body_text = candidate_text
                        if len(body_text) > 100:
                            break
        
        if not body_text:
            # Fallback: get all p tags in main container if possible
            paragraphs = soup.find_all('p')
            body_text = "\n".join([p.get_text().strip() for p in paragraphs if len(p.get_text().strip()) > 20])
            
        return body_text
    except Exception as e:
        print(f"Error fetching article {url}: {e}")
        return ""

def scrape_page(site_config, page_num):
    url = site_config["start_url"]
    
    # Handle pagination
    if page_num > 1:
        if site_config["pagination_type"] == "query_param":
            if "?" in url:
                url += f"&{site_config['page_param']}={page_num}"
            else:
                url += f"?{site_config['page_param']}={page_num}"
        elif site_config["pagination_type"] == "next_link":
            # For next_link, we assume the previous page scraping would return the next link
            # But for parallel execution, we might need to guess the pattern or scrape sequentially.
            # Here we assume a query param pattern works for most or we construct it.
            # Many sites support ?page=N even if they use rel="next"
            if "?" in url:
                url += f"&page={page_num}"
            else:
                url += f"?page={page_num}"
                
    print(f"Scraping {site_config['name']} page {page_num}: {url}")
    
    page_results = []
    try:
        response = requests.get(url, headers=HEADERS, timeout=15, verify=False)
        if response.status_code != 200:
            print(f"Failed to load {url}: {response.status_code}")
            return []

        # Check for IRNA JS redirect (basic check)
        if "irna.ir" in url and "location.reload" in response.text:
            print(f"Skipping {url} due to JS redirect protection.")
            return []

        soup = BeautifulSoup(response.text, 'html.parser')
        items = soup.select(site_config["item_selector"])
        
        if not items:
            print(f"No items found on {url}")
            return []
            
        print(f"Found {len(items)} items on {url}")
        
        # Process items in parallel to get full text
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            future_to_item = {}
            for item in items:
                try:
                    title_el = item.select_one(site_config["title_selector"])
                    if not title_el:
                        continue
                        
                    title = title_el.get_text().strip()
                    link = title_el['href'] if title_el.has_attr('href') else site_config["link_selector"] and item.select_one(site_config["link_selector"])['href']
                    
                    if not link:
                        continue
                        
                    # Fix relative URLs
                    if not link.startswith("http"):
                        link = urljoin(url, link)
                        
                    future = executor.submit(get_full_text, link)
                    future_to_item[future] = {
                        "source": site_config["name"],
                        "title": title,
                        "link": link,
                        "page": page_num
                    }
                except Exception as e:
                    print(f"Error parsing item: {e}")
                    
            for future in concurrent.futures.as_completed(future_to_item):
                data = future_to_item[future]
                try:
                    full_text = future.result()
                    data["full_text"] = full_text
                    page_results.append(data)
                except Exception as e:
                    print(f"Error getting full text for {data['link']}: {e}")
                    
        return page_results
        
    except Exception as e:
        print(f"Error scraping {url}: {e}")
        return []

def save_batch(batch):
    if not batch:
        return
    
    file_exists = os.path.isfile(OUTPUT_FILE)
    
    with open(OUTPUT_FILE, 'a', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=["source", "title", "link", "page", "full_text"])
        if not file_exists:
            writer.writeheader()
        writer.writerows(batch)

def main():
    # Initialize file with header if it doesn't exist
    if not os.path.isfile(OUTPUT_FILE):
        with open(OUTPUT_FILE, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.DictWriter(f, fieldnames=["source", "title", "link", "page", "full_text"])
            writer.writeheader()

    buffer = []
    total_saved = 0
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = []
        for site in SITES:
            # Schedule pages for each site
            # Note: Parallelizing pages might hit rate limits or issues if next_link logic is strictly required.
            # But assuming ?page=N works, we can parallelize.
            for i in range(1, MAX_PAGES + 1):
                futures.append(executor.submit(scrape_page, site, i))
                
        for future in concurrent.futures.as_completed(futures):
            try:
                page_items = future.result()
                if page_items:
                    buffer.extend(page_items)
                    
                    # Save every 100 items
                    if len(buffer) >= 100:
                        save_batch(buffer)
                        total_saved += len(buffer)
                        print(f"Saved batch of {len(buffer)} items. Total saved: {total_saved}")
                        buffer = []
                        
            except Exception as e:
                print(f"Page scrape failed: {e}")

    # Save remaining items
    if buffer:
        save_batch(buffer)
        total_saved += len(buffer)
        print(f"Saved final batch. Total saved: {total_saved}")
    else:
        print(f"Scraping completed. Total saved: {total_saved}")


if __name__ == "__main__":
    # Disable SSL warnings
    import urllib3
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    main()
