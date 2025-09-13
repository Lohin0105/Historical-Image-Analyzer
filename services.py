import re
import numpy as np
import cv2


def extract_title_from_context(ctx: str) -> str:
    """Extract a plausible artifact title from the analysis context."""
    try:
        if not ctx:
            return ""
        # Prefer explicit trailing markers
        for line in ctx.split('\n'):
            s = line.strip()
            if s.lower().startswith('name:'):
                return s.split(':', 1)[1].strip()
        # Fallback: first markdown header
        for line in ctx.split('\n'):
            s = line.strip()
            if s.startswith('#'):
                return s.lstrip('#').strip('*:- ').strip()
        # Otherwise take the first informative sentence fragment
        for line in ctx.split('\n'):
            s = line.strip()
            if s and not s.lower().startswith(('time period:', 'significance:', 'context:')):
                return s.split('.')[0][:120].strip()
        return ""
    except Exception:
        return ""


def is_specific_title(title: str) -> bool:
    """Heuristic to decide if a title is meaningful (not generic like 'image', 'IMG_1234', 'Images (3)')."""
    if not title:
        return False
    t = title.strip()
    if len(t) < 3:
        return False
    lower = t.lower()
    generic_words = ['image', 'images', 'img', 'picture', 'photo', 'screenshot', 'whatsapp', 'scan', 'untitled']
    if any(g in lower for g in generic_words):
        return False
    # Reject titles like "Images (3)" or any with parentheses containing only digits
    if re.search(r"\(\s*\d+\s*\)", lower):
        return False
    # Avoid mostly digits
    digits = sum(c.isdigit() for c in t)
    if digits and digits / max(1, len(t)) > 0.4:
        return False
    # Looks specific enough
    return True


def answer_from_context(question: str, ctx: str) -> str:
    """Lightweight extractor to answer common questions directly from the analysis text.
    Handles: when (time period/date), who (creator/builder), where (origin/location), materials/technique.
    Returns empty string if no confident snippet found.
    """
    if not question or not ctx:
        return ""
    q = question.lower()
    lines = [l.strip() for l in ctx.split('\n') if l.strip()]

    def find_by_keywords(keywords):
        """Find the first line that contains any of the given keywords.
        Uses word-boundary matching for alphabetic keywords to avoid partial matches like 'architect' in 'architecture'.
        """
        for l in lines:
            low = l.lower()
            for k in keywords:
                k_low = k.lower()
                # Skip misleading 'type' lines when looking for creators
                if 'type' in low and any(w in k_low for w in ['creator', 'artist', 'sculptor', 'architect', 'constructed by', 'built by', 'commissioned by', 'patron']):
                    continue
                # Use word boundary when keyword is purely alphabetic/spaces
                if re.fullmatch(r"[a-z ]+", k_low):
                    if re.search(r"\b" + re.escape(k_low) + r"\b", low):
                        return l.strip('- ').strip()
                else:
                    if k_low in low:
                        return l.strip('- ').strip()
        return ""

    # Who/Creator (placed BEFORE 'when' to ensure 'who built it' matches correctly)
    if any(w in q for w in ['who', 'creator', 'artist', 'author', 'maker', 'built', 'builder', 'constructed by', 'commissioned']):
        # 1) Prefer labeled lines and return value after colon
        role_labels = ['creator', 'artist', 'sculptor', 'architect', 'builder', 'built by', 'constructed by', 'commissioned by', 'patron']
        label_regex = re.compile(r"^(creator|artist|sculptor|architect|builder|built by|constructed by|commissioned by|patron)\s*:\s*(.+)$", re.IGNORECASE)
        for l in lines:
            low = l.lower().strip('- ').strip()
            if low.startswith('type:') or 'official name/title' in low:
                continue
            m = label_regex.match(l)
            if m:
                return f"{m.group(1).title()}: {m.group(2).strip()}"

        # 2) Keyword match as backup
        ans = find_by_keywords(role_labels)
        if ans:
            # Avoid returning misleading bullets
            low = ans.lower()
            if low.startswith('type:') or 'official name/title' in low:
                pass
            else:
                parts = ans.split(':', 1)
                return (parts[1] if len(parts) > 1 else ans).strip()

        # 3) Regex for inline phrasing 'built by ...' or 'constructed by ...'
        m = re.search(r"(?:built|constructed) by\s+([A-Z][\w .'-]+)", ctx, re.IGNORECASE)
        if m:
            return f"Built by: {m.group(1).strip()}"

    # When/Time (remove 'built' to avoid collision with 'who built')
    if any(w in q for w in ['when', 'date', 'time', 'period', 'year', 'constructed']):
        # Prefer explicit marker
        for l in lines:
            if l.lower().startswith('time period:'):
                return l
        ans = find_by_keywords(['estimated creation date', 'creation date', 'dated', 'time period', 'built in', 'constructed in', 'century'])
        if ans:
            return ans

    # Where/Location
    if any(w in q for w in ['where', 'location', 'place', 'country', 'origin', 'from where']):
        # Prefer explicit marker
        ans = find_by_keywords(['original location', 'current location', 'origin', 'located in', 'from', 'discovered at', 'location'])
        if ans:
            # Avoid returning unrelated title bullets
            if 'official name/title' in ans.lower() or 'name/title' in ans.lower():
                pass
            else:
                # If there's a colon, return content after it for clarity
                parts = ans.split(':', 1)
                return (parts[1] if len(parts) > 1 else ans).strip()
        # Fallback: try a simple inline extraction like "located in X" or "in City, State"
        m = re.search(r"(?:located in|in|at)\s+([A-Z][A-Za-z\- ]+(?:,\s*[A-Z][A-Za-z\- ]+)*)", ctx)
        if m:
            return f"Location: {m.group(1).strip()}"

    # Materials/Technique
    if any(w in q for w in ['material', 'made', 'construction', 'technique', 'stone', 'bronze', 'wood', 'marble', 'clay']):
        ans = find_by_keywords(['materials', 'construction techniques', 'carved', 'cast', 'painted', 'bronze', 'marble', 'stone', 'wood', 'clay'])
        if ans:
            return ans

    # Significance/Meaning
    if any(w in q for w in ['why', 'significance', 'important', 'meaning', 'symbolism']):
        ans = find_by_keywords(['historical significance', 'significance', 'symbolism', 'cultural meaning'])
        if ans:
            return ans

    return ""


def extract_image_features(image_data):
    """Extract advanced features from image for similarity matching"""
    try:
        # Convert PIL image to OpenCV format
        img_array = np.array(image_data)
        img_cv = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)

        # Extract color histogram
        hist_b = cv2.calcHist([img_cv], [0], None, [256], [0, 256])
        hist_g = cv2.calcHist([img_cv], [1], None, [256], [0, 256])
        hist_r = cv2.calcHist([img_cv], [2], None, [256], [0, 256])

        # Extract texture features using Gabor filters
        gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY)

        # Basic shape analysis
        edges = cv2.Canny(gray, 50, 150)
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        features = {
            'color_histogram': {
                'blue': hist_b.flatten().tolist()[:50],  # Reduced for storage
                'green': hist_g.flatten().tolist()[:50],
                'red': hist_r.flatten().tolist()[:50]
            },
            'shape_complexity': len(contours),
            'edge_density': np.sum(edges) / (edges.shape[0] * edges.shape[1])
        }

        return features
    except Exception as e:
        print(f"Feature extraction error: {e}")
        return {}


def analyze_image_technical_detailed(image_data):
    """Perform comprehensive technical analysis on the uploaded image"""
    try:
        img_array = np.array(image_data)
        height, width = img_array.shape[:2]
        channels = img_array.shape[2] if len(img_array.shape) > 2 else 1
        total_pixels = height * width

        # Convert to different color spaces
        img_cv = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)
        gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY)

        # Real contour detection with area filtering
        edges = cv2.Canny(gray, 50, 150)
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        significant_contours = [c for c in contours if cv2.contourArea(c) > 50]

        # Edge density calculation
        edge_pixels = np.sum(edges > 0)
        edge_density = (edge_pixels / total_pixels) * 100

        # Color analysis
        colors = img_array.reshape(-1, 3)
        unique_colors = len(np.unique(colors.view(np.dtype((np.void, colors.dtype.itemsize * colors.shape[1])))))

        # Brightness and contrast
        brightness = np.mean(gray)
        contrast = np.std(gray)

        return {
            'shape_complexity': len(significant_contours),
            'edge_density': round(edge_density, 4),
            'unique_colors': unique_colors,
            'brightness': round(brightness, 1),
            'contrast': round(contrast, 1),
            'dimensions': f"{width}x{height}",
            'total_pixels': total_pixels
        }

    except Exception as e:
        print(f"Technical analysis error: {e}")
        return {'error': str(e)}


def get_historical_timeline(artifact_info):
    """Generate interactive timeline based on artifact analysis"""
    try:
        # Extract dates and periods from analysis
        dates = re.findall(r'\b(\d{1,4})\s*(BC|AD|CE|BCE)?\b', artifact_info)
        periods = re.findall(r'\b(Ancient|Medieval|Renaissance|Victorian|Modern|Contemporary|Classical|Baroque|Gothic)\b', artifact_info, re.IGNORECASE)

        timeline_events = []

        # Add extracted dates
        for date_match in dates:
            year = int(date_match[0])
            era = date_match[1] if date_match[1] else 'CE'

            if era in ['BC', 'BCE']:
                year = -year

            timeline_events.append({
                'year': year,
                'event': f"Artifact from this period",
                'type': 'artifact'
            })

        # Add historical context events
        context_events = [
            {'year': -3000, 'event': 'Bronze Age begins', 'type': 'period'},
            {'year': -800, 'event': 'Iron Age begins', 'type': 'period'},
            {'year': 476, 'event': 'Fall of Roman Empire', 'type': 'historical'},
            {'year': 1453, 'event': 'Fall of Constantinople', 'type': 'historical'},
            {'year': 1492, 'event': 'Columbus reaches Americas', 'type': 'historical'},
            {'year': 1789, 'event': 'French Revolution begins', 'type': 'historical'},
            {'year': 1914, 'event': 'World War I begins', 'type': 'historical'},
        ]

        # Combine and sort events
        all_events = timeline_events + context_events
        all_events.sort(key=lambda x: x['year'])

        return all_events[:20]  # Return top 20 events

    except Exception as e:
        print(f"Timeline generation error: {e}")
        return []


def extract_locations_from_text(text):
    """Extract geographical locations from the analysis text"""
    import re

    # Common location patterns and keywords
    location_patterns = [
        r'(?:from|in|at|near|located in|found in|originated in|built in)\s+([A-Z][a-zA-Z\s,]+?)(?:\s|,|\.)',
        r'([A-Z][a-zA-Z\s]+(?:Egypt|Greece|Rome|Italy|France|England|China|India|Japan|Mexico|Peru|Turkey|Iran|Iraq|Syria|Jordan|Israel|Palestine|Lebanon|Cyprus|Malta|Spain|Portugal|Germany|Austria|Netherlands|Belgium|Switzerland|Czech|Poland|Hungary|Romania|Bulgaria|Croatia|Serbia|Bosnia|Montenegro|Albania|Macedonia|Slovenia|Slovakia|Lithuania|Latvia|Estonia|Finland|Sweden|Norway|Denmark|Iceland|Ireland|Scotland|Wales|Russia|Ukraine|Belarus|Georgia|Armenia|Azerbaijan|Kazakhstan|Uzbekistan|Turkmenistan|Kyrgyzstan|Tajikistan|Afghanistan|Pakistan|Bangladesh|Sri Lanka|Nepal|Bhutan|Myanmar|Thailand|Cambodia|Laos|Vietnam|Malaysia|Singapore|Indonesia|Philippines|Australia|New Zealand|Canada|USA|America|Brazil|Argentina|Chile|Colombia|Venezuela|Ecuador|Peru|Bolivia|Paraguay|Uruguay|Guyana|Suriname|Morocco|Algeria|Tunisia|Libya|Sudan|Ethiopia|Kenya|Tanzania|Uganda|Rwanda|Burundi|Congo|Cameroon|Nigeria|Ghana|Mali|Senegal|Mauritania|Niger|Chad|Central African|South Africa|Botswana|Namibia|Zambia|Zimbabwe|Mozambique|Madagascar|Mauritius|Seychelles))',
        r'(Alexandria|Athens|Rome|Constantinople|Istanbul|Cairo|Damascus|Baghdad|Jerusalem|Babylon|Persepolis|Petra|Palmyra|Ephesus|Troy|Delphi|Olympia|Sparta|Thebes|Memphis|Luxor|Karnak|Giza|Saqqara|Abydos|Dendera|Edfu|Kom Ombo|Philae|Abu Simbel|Nubia|Kush|Meroe|Axum|Lalibela|Great Zimbabwe|Timbuktu|Benin City|Ife|Nok|Carthage|Leptis Magna|Cyrenaica|Fayum|Siwa|Bahariya|Dakhla|Kharga|Farafra)'
    ]

    locations = []

    for pattern in location_patterns:
        matches = re.finditer(pattern, text, re.IGNORECASE)
        for match in matches:
            location_name = match.group(1).strip() if len(match.groups()) > 0 else match.group(0).strip()
            # Clean up the location name
            location_name = re.sub(r'^(from|in|at|near|located in|found in|originated in|built in)\s+', '', location_name, flags=re.IGNORECASE)
            location_name = re.sub(r'[,\n].*$', '', location_name).strip()

            if len(location_name) > 2 and location_name not in [loc['name'] for loc in locations]:
                locations.append({
                    'name': location_name,
                    'context': text[max(0, match.start()-30):match.end()+30].strip()
                })

    return locations[:3]  # Limit to 3 most relevant locations


def sanitize_non_english(text, target_language):
    """Remove residual English from non-English outputs.
    - Strips parenthetical English-only phrases
    - Removes standalone Latin-only lines
    """
    try:
        if not text:
            return text
        # Remove parenthetical pure ASCII phrases that likely denote English clarifications
        text = re.sub(r"\([^\u0900-\u097F\u0980-\u09FF\u0A80-\u0AFF\u0B00-\u0B7F\u0B80-\u0BFF\u0C00-\u0C7F\u0C80-\u0CFF\u0D00-\u0D7F\u0D80-\u0DFF\u0600-\u06FF\u0400-\u04FF\u4E00-\u9FFF][^)]*\)", "", text)
        # Drop lines that are purely ASCII when target is not English
        if target_language != 'en':
            lines = []
            for l in text.split('\n'):
                s = l.strip()
                if not s:
                    lines.append(l)
                    continue
                # keep if contains any non-ascii
                if re.search(r"[^\x00-\x7F]", s):
                    lines.append(l)
            text = "\n".join(lines)
        return text
    except Exception:
        return text
