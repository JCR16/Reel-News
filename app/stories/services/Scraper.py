from scrapling import StealthyFetcher
import re

# 1. Setup (unchanged)
StealthyFetcher.configure(adaptive=True)   # set once, before any fetch

url = "https://www.foxnews.com/politics/john-bolton-sentenced-six-months-classified-documents-iran-hacking" #Replace this url with any news article

page = StealthyFetcher.fetch(url)          # called on the class, no instance

# 2. Extract the headline 
headline_elements = page.css('h1')
headline = (
    headline_elements[0].get_all_text(strip=True)
    if headline_elements else "No Headline Found"
)
print(f"Headline: {headline}\n" + "=" * 50)

# 3. Extract the body text  
paragraphs = page.css('article p')     # wider than .article-body, so the case names come back

junk = (
    "Get the latest updates",
    "By entering your email",
    "Subscribed",
    "You've successfully subscribed",
    "This material may not be published",
)

# Photo credit at the end of a caption, 
caption_end = re.compile(r"\([^()]*(Reuters|AP|Getty|Sipa|Fox News|Photo)[^()]*\)\s*$")

seen, chunks = set(), []
for p in paragraphs:
    text = p.get_all_text(separator=" ", strip=True)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)   # remove the space before punctuation

    if not text or text in seen or text.startswith(junk):
        continue
    if text.isupper():                              # promo headlines for other stories
        continue
    if caption_end.search(text):                    # photo captions
        continue

    seen.add(text)
    chunks.append(text)

body_text = "\n\n".join(chunks)

if body_text:
    print(body_text)
else:
    print("Could not isolate the article body text structure.")