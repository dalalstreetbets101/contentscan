import os
import sys
import json
import datetime
import urllib.request
import urllib.error
import re
import subprocess
import time
import source_check
import precheck
import reserve_batch
import recovery
import verify_audit
import report_format

# Reconfigure stdout to use utf-8 to avoid encoding errors in the terminal
sys.stdout.reconfigure(encoding='utf-8')

DIRECTORY = os.path.dirname(os.path.abspath(__file__))

def load_env():
    env_vars = {}
    env_path = os.path.join(DIRECTORY, ".env")
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    env_vars[k.strip()] = v.strip()
    return env_vars

def clean_url(url):
    url = url.split("?")[0]
    return url.strip().lower()

def strip_code_fences(text):
    text = text.strip()
    text = re.sub(r"^```markdown\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^```\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()

def validate_generated_report(report_text, candidates_data):
    # Helper to check sentence & word counts for "Why it matters:"
    def check_why_it_matters(val):
        words = val.split()
        cleaned_val = re.sub(r'(?<!\w)([A-Z]\.)(?!\w)', '', val)
        cleaned_val = re.sub(r'\bcult\.fit\b', 'cultfit', cleaned_val, flags=re.IGNORECASE)
        sentences = re.split(r'[.!?]+', cleaned_val)
        sentences = [s for s in sentences if s.strip()]
        return len(words), len(sentences)

    errors = []
    penalty_score = 0
    counts = {"breaking": 0, "business": 0, "evergreen": 0, "total": 0}
    
    # Basic Checks
    if not report_text.strip().startswith("DAILY CONTENT REPORT"):
        errors.append("Report must start with 'DAILY CONTENT REPORT'")
        penalty_score += 10
        
    date_match = re.search(r"Date:\s*(\d{4}-\d{2}-\d{2})", report_text)
    if not date_match:
        errors.append("Date: YYYY-MM-DD is missing or improperly formatted")
        penalty_score += 10
        
    # Check major sections
    sections_needed = ["TOP 5 BREAKING NEWS", "TOP 5 BUSINESS STORIES", "TOP 5 EVERGREEN FACTS"]
    for sec in sections_needed:
        if sec not in report_text:
            errors.append(f"Missing required section: '{sec}'")
            penalty_score += 5000
            
    if not (re.search(r"TODAY'S TOP \d+ PRIORITY POSTS", report_text) or "TODAY'S TOP 3 PRIORITY POSTS" in report_text):
        errors.append("Missing required section: 'TODAY'S TOP 3 PRIORITY POSTS'")
        penalty_score += 2000
        
    parts = re.split(r"TOP 5 BREAKING NEWS|TOP 5 BUSINESS STORIES|TOP 5 EVERGREEN FACTS|TODAY'S TOP \d+ PRIORITY POSTS", report_text)
    if len(parts) < 5:
        # Heavily penalize truncated or unparseable output
        penalty_score += 30000
        return False, ["Unable to parse the report sections properly (severely truncated)"], penalty_score, counts
        
    breaking_part = parts[1].strip("-\n\r ")
    business_part = parts[2].strip("-\n\r ")
    evergreen_part = parts[3].strip("-\n\r ")
    priority_part = parts[4].strip("-\n\r ")
    
    # 1. BREAKING NEWS check
    breaking_items = re.split(r"\n\s*\d+\.\s+", "\n" + breaking_part)
    breaking_items = [it.strip() for it in breaking_items if it.strip()]
    counts["breaking"] = len(breaking_items)
    if len(breaking_items) != 5:
        errors.append(f"Breaking News count is {len(breaking_items)} instead of 5")
        penalty_score += abs(5 - len(breaking_items)) * 2000
        
    for idx, item in enumerate(breaking_items):
        lines = [l.strip() for l in item.split("\n") if l.strip()]
        if not lines:
            errors.append(f"Breaking News {idx+1} is empty")
            penalty_score += 1000
            continue
        headline = lines[0]
        if not headline.endswith(" -"):
            errors.append(f"Breaking News {idx+1} headline must end with space-hyphen (' -'), got: '{headline}'")
            penalty_score += 1
            
        fields = ["Category:", "Source:", "Why it matters:", "1 Line Summary:", "Caption Hook:", "Suggested Thumbnail:", "Virality Score:", "ENGAGEMENT TRIGGER:", "QUESTION:", "Source URL:"]
        for field in fields:
            if not any(l.startswith(field) for l in lines):
                errors.append(f"Breaking News {idx+1} missing field: '{field}'")
                penalty_score += 100 if field != "Source URL:" else 500
                
        why_line = next((l for l in lines if l.startswith("Why it matters:")), "")
        if why_line:
            val = why_line.split("Why it matters:", 1)[1].strip()
            w_count, s_count = check_why_it_matters(val)
            if w_count > 40:
                errors.append(f"Breaking News {idx+1} 'Why it matters' is {w_count} words (max 40): '{val}'")
                penalty_score += 1
            if s_count > 2:
                errors.append(f"Breaking News {idx+1} 'Why it matters' has {s_count} sentences (max 2): '{val}'")
                penalty_score += 1
                
        thumb_line = next((l for l in lines if l.startswith("Suggested Thumbnail:")), "")
        if thumb_line:
            val = thumb_line.split("Suggested Thumbnail:", 1)[1].strip()
            w_count = len(val.split())
            if w_count < 3 or w_count > 6:
                errors.append(f"Breaking News {idx+1} thumbnail must be 3-6 words, got {w_count}: '{val}'")
                penalty_score += 1

        q_line = next((l for l in lines if l.startswith("QUESTION:")), "")
        if q_line:
            val = q_line.split("QUESTION:", 1)[1].strip()
            w_count = len(val.split())
            if w_count > 15:
                errors.append(f"Breaking News {idx+1} 'QUESTION' is {w_count} words (max 15): '{val}'")
                penalty_score += 1
            if not val.endswith("?"):
                errors.append(f"Breaking News {idx+1} 'QUESTION' must end with a question mark '?': '{val}'")
                penalty_score += 1

    # 2. BUSINESS STORIES check
    business_items = re.split(r"\n\s*\d+\.\s+", "\n" + business_part)
    business_items = [it.strip() for it in business_items if it.strip()]
    counts["business"] = len(business_items)
    if len(business_items) != 5:
        errors.append(f"Business Stories count is {len(business_items)} instead of 5")
        penalty_score += abs(5 - len(business_items)) * 2000
        
    for idx, item in enumerate(business_items):
        lines = [l.strip() for l in item.split("\n") if l.strip()]
        if not lines:
            errors.append(f"Business Stories {idx+1} is empty")
            penalty_score += 1000
            continue
        headline = lines[0]
        if not headline.endswith("-") or headline.endswith(" -"):
            errors.append(f"Business Stories {idx+1} headline must end with hyphen without preceding space ('-'), got: '{headline}'")
            penalty_score += 1
            
        fields = ["Source:", "Why it matters:", "1 Line Summary:", "Caption Hook:", "Suggested Thumbnail:", "Virality Score:", "ENGAGEMENT TRIGGER:", "QUESTION:", "Source URL:"]
        for field in fields:
            if not any(l.startswith(field) for l in lines):
                errors.append(f"Business Stories {idx+1} missing field: '{field}'")
                penalty_score += 100 if field != "Source URL:" else 500
                
        why_line = next((l for l in lines if l.startswith("Why it matters:")), "")
        if why_line:
            val = why_line.split("Why it matters:", 1)[1].strip()
            w_count, s_count = check_why_it_matters(val)
            if w_count > 40:
                errors.append(f"Business Stories {idx+1} 'Why it matters' is {w_count} words (max 40): '{val}'")
                penalty_score += 1
            if s_count > 2:
                errors.append(f"Business Stories {idx+1} 'Why it matters' has {s_count} sentences (max 2): '{val}'")
                penalty_score += 1
                
        thumb_line = next((l for l in lines if l.startswith("Suggested Thumbnail:")), "")
        if thumb_line:
            val = thumb_line.split("Suggested Thumbnail:", 1)[1].strip()
            w_count = len(val.split())
            if w_count < 3 or w_count > 6:
                errors.append(f"Business Stories {idx+1} thumbnail must be 3-6 words, got {w_count}: '{val}'")
                penalty_score += 1

        q_line = next((l for l in lines if l.startswith("QUESTION:")), "")
        if q_line:
            val = q_line.split("QUESTION:", 1)[1].strip()
            w_count = len(val.split())
            if w_count > 15:
                errors.append(f"Business Stories {idx+1} 'QUESTION' is {w_count} words (max 15): '{val}'")
                penalty_score += 1
            if not val.endswith("?"):
                errors.append(f"Business Stories {idx+1} 'QUESTION' must end with a question mark '?': '{val}'")
                penalty_score += 1

    # 3. EVERGREEN FACTS check
    evergreen_items = re.split(r"\n\s*\d+\.\s+", "\n" + evergreen_part)
    evergreen_items = [it.strip() for it in evergreen_items if it.strip()]
    counts["evergreen"] = len(evergreen_items)
    if len(evergreen_items) != 5:
        errors.append(f"Evergreen Facts count is {len(evergreen_items)} instead of 5")
        penalty_score += abs(5 - len(evergreen_items)) * 2000
        
    for idx, item in enumerate(evergreen_items):
        lines = [l.strip() for l in item.split("\n") if l.strip()]
        if not lines:
            errors.append(f"Evergreen Facts {idx+1} is empty")
            penalty_score += 1000
            continue
        topic = lines[0]
        if not topic.endswith("-") or topic.endswith(" -"):
            errors.append(f"Evergreen Facts {idx+1} topic must end with hyphen without preceding space ('-'), got: '{topic}'")
            penalty_score += 1
            
        fields = ["Headline :", "Source:", "Why it matters:", "1 line Summary:", "Why people care:", "Caption Hook:", "Suggested Thumbnail:", "Virality Score:", "ENGAGEMENT TRIGGER:", "QUESTION:", "Source URL:"]
        for field in fields:
            if not any(l.startswith(field) for l in lines):
                errors.append(f"Evergreen Facts {idx+1} missing field: '{field}'")
                penalty_score += 100 if field != "Source URL:" else 500
                
        why_line = next((l for l in lines if l.startswith("Why it matters:")), "")
        if why_line:
            val = why_line.split("Why it matters:", 1)[1].strip()
            w_count, s_count = check_why_it_matters(val)
            if w_count > 40:
                errors.append(f"Evergreen Facts {idx+1} 'Why it matters' is {w_count} words (max 40): '{val}'")
                penalty_score += 1
            if s_count > 2:
                errors.append(f"Evergreen Facts {idx+1} 'Why it matters' has {s_count} sentences (max 2): '{val}'")
                penalty_score += 1
                
        thumb_line = next((l for l in lines if l.startswith("Suggested Thumbnail:")), "")
        if thumb_line:
            val = thumb_line.split("Suggested Thumbnail:", 1)[1].strip()
            w_count = len(val.split())
            if w_count < 3 or w_count > 6:
                errors.append(f"Evergreen Facts {idx+1} thumbnail must be 3-6 words, got {w_count}: '{val}'")
                penalty_score += 1

        q_line = next((l for l in lines if l.startswith("QUESTION:")), "")
        if q_line:
            val = q_line.split("QUESTION:", 1)[1].strip()
            w_count = len(val.split())
            if w_count > 15:
                errors.append(f"Evergreen Facts {idx+1} 'QUESTION' is {w_count} words (max 15): '{val}'")
                penalty_score += 1
            if not val.endswith("?"):
                errors.append(f"Evergreen Facts {idx+1} 'QUESTION' must end with a question mark '?': '{val}'")
                penalty_score += 1

    counts["total"] = counts["breaking"] + counts["business"] + counts["evergreen"]
    if counts["total"] < 15:
        penalty_score += (15 - counts["total"]) * 2000

    # 4. Spacing checks
    all_lines = report_text.split("\n")
    for idx, l in enumerate(all_lines[:-1]):
        if l.strip() and all_lines[idx+1].strip():
            labels = ["Category:", "Source:", "Why it matters:", "1 Line Summary:", "1 line Summary:", "Caption Hook:", "Suggested Thumbnail:", "Virality Score:", "Source URL:", "Why people care:", "Headline :", "ENGAGEMENT TRIGGER:", "QUESTION:"]
            if any(l.strip().startswith(lbl) for lbl in labels) or any(all_lines[idx+1].strip().startswith(lbl) for lbl in labels):
                errors.append(f"Line {idx+1} and {idx+2} have no blank line between them: '{l.strip()}' and '{all_lines[idx+1].strip()}'")
                penalty_score += 1

    # 5. Geographic Mix validation using URLs
    indian_feeds = {"Indian_Corporate", "Indian_Startups", "Indian_IPOs_Markets"}
    indian_count = 0
    intl_count = 0
    url_to_feed = {clean_url(c["url"]): c["feed"] for c in candidates_data}
    
    extracted_urls = re.findall(r"Source URL:\s*(https?://[^\s\n\r]+)", report_text)
    for url in extracted_urls:
        c_url = clean_url(url)
        matched_feed = None
        if c_url in url_to_feed:
            matched_feed = url_to_feed[c_url]
        else:
            for k, v in url_to_feed.items():
                if k in c_url or c_url in k:
                    matched_feed = v
                    break
        
        if matched_feed:
            if matched_feed in indian_feeds:
                indian_count += 1
            else:
                intl_count += 1

    if len(extracted_urls) == 15:
        if indian_count < 7:
            errors.append(f"Geographic mix invalid: Found {indian_count} Indian and {intl_count} International stories based on URL mapping.")
            penalty_score += 10

    is_valid = (len(errors) == 0 and counts["total"] == 15)
    return is_valid, errors, penalty_score, counts

def main(scan=False):
    from daily_guard import run_once
    return run_once(DIRECTORY, compile_today, scan)


def compile_today(today):
    report_file = os.path.join(DIRECTORY, "reports", f"report_{today}.md")
    
    # 2. Load API key (checks .env or environment variable)
    env = load_env()
    api_key = env.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if not api_key or api_key == "YOUR_GEMINI_API_KEY_HERE":
        print("ERROR: GEMINI_API_KEY is not configured in .env file or environment variables.")
        return

    # 4. Read history for deduplication
    history_file = os.path.join(DIRECTORY, "history.json")
    history_list = []
    if os.path.exists(history_file):
        with open(history_file, "r", encoding="utf-8") as f:
            history_list = json.load(f)
            
    recent_headlines = [h["headline"] for h in history_list[-80:] if isinstance(h, dict) and isinstance(h.get("headline"), str)] if history_list else []

    state = recovery.Checkpoint(DIRECTORY,today)
    items = state.data.get("candidates")
    if not items:
        feed_health = {}
        items = source_check.collect({h["url"] for h in history_list if isinstance(h, dict) and h.get("url")}, health=feed_health, history_entries=history_list)
        state.data["feed_health"] = feed_health
        state.save()
        if len(items)>=15:
            state.data["candidates"]=items
            state.save()
    if len(items) < 15:
        raise SystemExit("Not enough source pairs. Nothing published.")

    # 5. Read AGENTS.md instructions
    agents_md_path = os.path.join(DIRECTORY, ".agents", "AGENTS.md")
    if not os.path.exists(agents_md_path):
        print("ERROR: AGENTS.md instructions not found.")
        return
        
    with open(agents_md_path, "r", encoding="utf-8") as f:
        instructions = f.read()

    pool = items

    # Two attempts at most, one generation and one independent text review each.
    models = ["gemini-3.5-flash-lite", "gemini-2.5-flash"]



    def generate(prompt, model, review=False, count=15):
        config = {"temperature": 0 if review else 0.15, "maxOutputTokens": 16384}
        if "2.5" in model:
            config["thinkingConfig"] = {"thinkingBudget": 512 if review else 0}
        config["responseMimeType"] = "application/json"
        if not review and count>15:
            prompt+="\nReturn a JSON array only. Each object has these exact keys: "+", ".join(report_format.PROPERTIES)+". All values are strings except score (integer)."
        elif not review:
            config["responseSchema"] = dict(report_format.SCHEMA,minItems=count,maxItems=count)
        payload = {"contents":[{"parts":[{"text":prompt}]}], "generationConfig":config}
        request = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            json.dumps(payload).encode(), {"Content-Type":"application/json","x-goog-api-key":api_key})
        def send():
            with urllib.request.urlopen(request,timeout=180) as response:
                choice = json.load(response)["candidates"][0]
            if choice.get("finishReason") != "STOP":
                raise ValueError("Incomplete response")
            return "".join(part.get("text","") for part in choice["content"]["parts"] if not part.get("thought")).strip()
        return state.call([model,payload],send)

    best_text = None
    for verifier in reversed(models):
        try:
            answers = json.loads(generate(precheck.request(pool), verifier, True))
            if (not isinstance(answers,list) or len(answers)!=len(pool)
                    or any(not isinstance(r,dict) or r.get("id")!=i for i,r in enumerate(answers,1))):
                raise ValueError("Incomplete screening")
            break
        except (ValueError, KeyError, IndexError, OSError, TypeError):
            print("Source review unavailable:", verifier)
    else:
        raise SystemExit("Source review unavailable. Nothing published.")
    pool = {url:r for url,r in precheck.screen(pool, answers).items()
            if not verify_audit.mismatched(r)}
    print("Corroborated pairs:", len(pool))
    try:
        best_text = reserve_batch.compile_batch(pool,today,instructions,recent_headlines,
                                                generate,models,state,validate_generated_report)
    except (ValueError,KeyError,TypeError,IndexError,OSError) as exc:
        raise SystemExit(f"Verification stopped: {exc}") from exc

    if state.data.get("manual_review"):
        from pathlib import Path
        folder=Path(DIRECTORY)/"manual-review"
        folder.mkdir(exist_ok=True)
        target=folder/f"report_{today}.md"
        target.with_suffix(".json").write_text(json.dumps(state.data["manual_review"],indent=2,ensure_ascii=False),encoding="utf8")
        target.write_text(best_text,encoding="utf8")
        print(f"Ready for manual review: {target}")
        return

    # Write report file
    os.makedirs(os.path.dirname(report_file), exist_ok=True)
    with open(report_file, "w", encoding="utf-8") as f:
        f.write(best_text)
    print(f"Report successfully compiled and written to: {report_file}")

    # Parse and Sync today's report into history.json
    print("Syncing generated report into history.json...")
    try:
        sections = re.split(r"TOP 5 ", best_text)
        history_entries = []
        
        # Breaking News
        if len(sections) > 1:
            breaking_part = sections[1].split("---")[0]
            items = re.split(r"\n\s*\d+\.\s+", "\n" + breaking_part)
            for item in items:
                lines = [line.strip() for line in item.split("\n") if line.strip()]
                if not lines or "BREAKING NEWS" in lines[0] or "DAILY CONTENT" in lines[0]:
                    continue
                title = re.sub(r"\s*-\s*$", "", lines[0]).strip()
                url = next((line.split("Source URL:", 1)[1].strip() for line in lines if line.startswith("Source URL:")), "")
                if title and url:
                    history_entries.append({"headline": title, "url": url, "date": today})

        # Business Stories
        if len(sections) > 2:
            business_part = sections[2].split("---")[0]
            items = re.split(r"\n\s*\d+\.\s+", "\n" + business_part)
            for item in items:
                lines = [line.strip() for line in item.split("\n") if line.strip()]
                if not lines or "BUSINESS STORIES" in lines[0]:
                    continue
                title = re.sub(r"\s*-\s*$", "", lines[0]).strip()
                url = next((line.split("Source URL:", 1)[1].strip() for line in lines if line.startswith("Source URL:")), "")
                if title and url:
                    history_entries.append({"headline": title, "url": url, "date": today})

        # Evergreen Facts
        if len(sections) > 3:
            evergreen_part = sections[3].split("---")[0]
            items = re.split(r"\n\s*\d+\.\s+", "\n" + evergreen_part)
            for item in items:
                lines = [line.strip() for line in item.split("\n") if line.strip()]
                if not lines:
                    continue
                title = next((line.split(":", 1)[1].strip() for line in lines if line.startswith("Headline :") or line.startswith("Headline:")), "")
                url = next((line.split("Source URL:", 1)[1].strip() for line in lines if line.startswith("Source URL:")), "")
                if title and url:
                    history_entries.append({"headline": title, "url": url, "date": today})

        # Load history
        if os.path.exists(history_file):
            with open(history_file, "r", encoding="utf-8") as f:
                history = json.load(f)
        else:
            history = []
        
        # Deduplicate urls
        existing_urls = {h["url"].lower() for h in history}
        new_added = 0
        for entry in history_entries:
            if entry["url"].lower() not in existing_urls:
                history.append(entry)
                new_added += 1
                
        if new_added > 0:
            import tempfile
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=DIRECTORY, delete=False) as f:
                json.dump(history, f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(f.name, history_file)
            print(f"Successfully added {new_added} entries to history.json.")
        else:
            print("No new entries added to history.json (already exists).")
    except Exception as e:
        print(f"Warning: Failed to sync history.json automatically: {e}")

    # Distribute to dashboard & Notion
    print("Running distribution to update data.js and Notion...")
    try:
        dist_script = os.path.join(DIRECTORY, "distribute_report.py")
        subprocess.run([sys.executable, dist_script], check=True, cwd=DIRECTORY)
        print("Dashboard data.js successfully updated.")
    except Exception as e:
        print(f"ERROR: Failed to run distribute_report.py: {e}")

if __name__ == "__main__":
    main(scan="--scan" in sys.argv)
