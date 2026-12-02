"""Detect when a user asks about a place different from their currently selected coastal location.

Matsya answers live marine/weather conditions strictly from the selected location's
canonical snapshot so answers never mix places. When a user asks about another place,
this module produces an exact, honest scope response plus coordinates for one-tap switching.
"""
from dataclasses import dataclass
import math
import re
from typing import Dict, Optional, Tuple


@dataclass(frozen=True)
class PlaceEntry:
    name: str
    lat: float
    lon: float
    region: str
    is_coastal: bool = True
    is_state: bool = False
    aliases: Tuple[str, ...] = ()


KNOWN_PLACES: Tuple[PlaceEntry, ...] = (
    # West Coast — Gujarat & Daman/Diu
    PlaceEntry("Veraval", 20.9000, 70.3700, "Gujarat", True, False, ("veraval", "veraval port", "વેરાવળ", "वेरावल")),
    PlaceEntry("Porbandar", 21.6417, 69.6293, "Gujarat", True, False, ("porbandar", "પોરબંદર", "पोरबंदर")),
    PlaceEntry("Okha", 22.4667, 69.0667, "Gujarat", True, False, ("okha", "ઓખા", "ओखा")),
    PlaceEntry("Dwarka", 22.2442, 68.9685, "Gujarat", True, False, ("dwarka", "દ્વારકા", "द्वारका")),
    PlaceEntry("Jamnagar", 22.4707, 70.0577, "Gujarat", True, False, ("jamnagar", "જામનગર", "जामनगर")),
    PlaceEntry("Mandvi", 22.8328, 69.3526, "Gujarat", True, False, ("mandvi", "માંડવી", "मांडवी")),
    PlaceEntry("Kandla", 23.0333, 70.2167, "Gujarat", True, False, ("kandla", "કંડલા", "कंडला")),
    PlaceEntry("Mundra", 22.8395, 69.7241, "Gujarat", True, False, ("mundra", "મુંદ્રા", "मुंद्रा")),
    PlaceEntry("Bhavnagar", 21.7645, 72.1519, "Gujarat", True, False, ("bhavnagar", "ભાવનગર", "भावनगर")),
    PlaceEntry("Surat", 21.1000, 72.7000, "Gujarat", True, False, ("surat", "hazira", "સુરત", "હજીરા", "सूरत")),
    PlaceEntry("Diu", 20.7144, 70.9874, "Daman and Diu", True, False, ("diu", "દીવ", "दीव")),
    PlaceEntry("Daman", 20.3974, 72.8328, "Daman and Diu", True, False, ("daman", "દમણ", "दमन")),
    PlaceEntry("Valsad", 20.5992, 72.9342, "Gujarat", True, False, ("valsad", "વલસાડ", "वलसाड")),
    PlaceEntry("Mangrol", 21.1227, 70.1149, "Gujarat", True, False, ("mangrol", "માંગરોળ")),
    # West Coast — Maharashtra & Goa
    PlaceEntry("Mumbai", 18.9220, 72.8347, "Maharashtra", True, False, ("mumbai", "bombay", "sassoon dock", "versova", "colaba", "मुंबई", "મુંબઈ", "মুম্বাই", "மும்பை")),
    PlaceEntry("Alibag", 18.6414, 72.8722, "Maharashtra", True, False, ("alibag", "alibaug", "अलिबाग")),
    PlaceEntry("Ratnagiri", 16.9902, 73.3120, "Maharashtra", True, False, ("ratnagiri", "रत्नागिरी", "रत्नागिरि")),
    PlaceEntry("Malvan", 16.0593, 73.4622, "Maharashtra", True, False, ("malvan", "मालवण")),
    PlaceEntry("Sindhudurg", 16.0419, 73.4600, "Maharashtra", True, False, ("sindhudurg", "सिंधुदुर्ग")),
    PlaceEntry("Goa", 15.4909, 73.8278, "Goa", True, False, ("goa", "panaji", "panjim", "vasco", "mormugao", "गोवा", "ગોવા", "கோவா", "ഗോവ")),
    # West Coast — Karnataka & Kerala
    PlaceEntry("Karwar", 14.8136, 74.1297, "Karnataka", True, False, ("karwar", "ಕಾರವಾರ", "कारवार")),
    PlaceEntry("Honnavar", 14.2797, 74.4439, "Karnataka", True, False, ("honnavar", "ಹೊನ್ನಾವರ")),
    PlaceEntry("Malpe", 13.3489, 74.7042, "Karnataka", True, False, ("malpe", "udupi", "ಮಲ್ಪೆ", "ಉಡುಪಿ")),
    PlaceEntry("Mangalore", 12.8700, 74.8400, "Karnataka", True, False, ("mangalore", "mangaluru", "ಮಂಗಳೂರು", "मंगलुरु", "मंगलोर")),
    PlaceEntry("Kannur", 11.8745, 75.3704, "Kerala", True, False, ("kannur", "കണ്ണൂർ")),
    PlaceEntry("Kozhikode", 11.2588, 75.7804, "Kerala", True, False, ("kozhikode", "calicut", "beypore", "കോഴിക്കോട്")),
    PlaceEntry("Kochi", 9.9312, 76.2673, "Kerala", True, False, ("kochi", "cochin", "munambam", "കൊച്ചി", "कोच्चि", "કોચી")),
    PlaceEntry("Alappuzha", 9.4981, 76.3388, "Kerala", True, False, ("alappuzha", "alleppey", "ആലപ്പുഴ")),
    PlaceEntry("Kollam", 8.8932, 76.6141, "Kerala", True, False, ("kollam", "quilon", "കൊല്ലം")),
    PlaceEntry("Thiruvananthapuram", 8.3806, 76.9800, "Kerala", True, False, ("thiruvananthapuram", "trivandrum", "vizhinjam", "തിരുവനന്തപുരം")),
    # East Coast — Tamil Nadu & Puducherry
    PlaceEntry("Kanyakumari", 8.0883, 77.5385, "Tamil Nadu", True, False, ("kanyakumari", "kanniyakumari", "கன்னியாகுமரி", "कन्याकुमारी")),
    PlaceEntry("Tuticorin", 8.7642, 78.1348, "Tamil Nadu", True, False, ("tuticorin", "thoothukudi", "தூத்துக்குடி")),
    PlaceEntry("Rameswaram", 9.2876, 79.3129, "Tamil Nadu", True, False, ("rameswaram", "rameshwaram", "pamban", "ராமேஸ்வரம்", "रामेश्वरम")),
    PlaceEntry("Nagapattinam", 10.7672, 79.8449, "Tamil Nadu", True, False, ("nagapattinam", "நாகப்பட்டினம்")),
    PlaceEntry("Cuddalore", 11.7480, 79.7714, "Tamil Nadu", True, False, ("cuddalore", "கடலூர்")),
    PlaceEntry("Puducherry", 11.9416, 79.8083, "Puducherry", True, False, ("puducherry", "pondicherry", "புதுச்சேரி", "पुदुचेरी")),
    PlaceEntry("Chennai", 13.0827, 80.2707, "Tamil Nadu", True, False, ("chennai", "madras", "kasimedu", "சென்னை", "चेन्नई", "ચેન્નાઈ", "చెన్నై")),
    # East Coast — Andhra Pradesh, Odisha & West Bengal
    PlaceEntry("Krishnapatnam", 14.2500, 80.1200, "Andhra Pradesh", True, False, ("krishnapatnam", "nellore")),
    PlaceEntry("Machilipatnam", 16.1875, 81.1389, "Andhra Pradesh", True, False, ("machilipatnam", "మచిలీపట్నం")),
    PlaceEntry("Kakinada", 16.9891, 82.2475, "Andhra Pradesh", True, False, ("kakinada", "కాకినాడ")),
    PlaceEntry("Visakhapatnam", 17.6868, 83.2185, "Andhra Pradesh", True, False, ("visakhapatnam", "vizag", "vishakhapatnam", "విశాఖపట్నం", "विशाखापट्टनम")),
    PlaceEntry("Gopalpur", 19.2647, 84.8620, "Odisha", True, False, ("gopalpur", "ଗୋପାଳପୁର")),
    PlaceEntry("Puri", 19.8135, 85.8312, "Odisha", True, False, ("puri", "ପୁରୀ", "पुरी")),
    PlaceEntry("Paradip", 20.3166, 86.6114, "Odisha", True, False, ("paradip", "paradeep", "ପାରାଦୀପ", "पारादीप")),
    PlaceEntry("Dhamra", 20.7931, 86.9012, "Odisha", True, False, ("dhamra", "ଧାମରା")),
    PlaceEntry("Digha", 21.6266, 87.5074, "West Bengal", True, False, ("digha", "দীঘা", "दीघा")),
    PlaceEntry("Haldia", 22.0257, 88.0583, "West Bengal", True, False, ("haldia", "হলদিয়া")),
    PlaceEntry("Kakdwip", 21.8763, 88.1853, "West Bengal", True, False, ("kakdwip", "frazerganj", "sundarbans", "sunderbans", "কাকদ্বীপ", "সুন্দরবন")),
    PlaceEntry("Kolkata", 22.5726, 88.3639, "West Bengal", True, False, ("kolkata", "calcutta", "কলকাতা", "कोलकाता")),
    # Islands
    PlaceEntry("Port Blair", 11.6234, 92.7265, "Andaman and Nicobar", True, False, ("port blair", "andaman", "nicobar", "पोर्ट ब्लेयर")),
    PlaceEntry("Kavaratti", 10.5669, 72.6417, "Lakshadweep", True, False, ("kavaratti", "lakshadweep", "minicoy", "लक्षद्वीप")),
    # Coastal States (treated as region references)
    PlaceEntry("Gujarat", 20.9000, 70.3700, "Gujarat", True, True, ("gujarat", "ગુજરાત", "गुजरात")),
    PlaceEntry("Maharashtra", 18.9220, 72.8347, "Maharashtra", True, True, ("maharashtra", "महाराष्ट्र", "મહારાષ્ટ્ર")),
    PlaceEntry("Karnataka", 12.8700, 74.8400, "Karnataka", True, True, ("karnataka", "ಕರ್ನಾಟಕ", "कर्नाटक")),
    PlaceEntry("Kerala", 9.9312, 76.2673, "Kerala", True, True, ("kerala", "കേരളം", "केरल")),
    PlaceEntry("Tamil Nadu", 13.0827, 80.2707, "Tamil Nadu", True, True, ("tamil nadu", "tamilnadu", "தமிழ்நாடு", "तमिलनाडु")),
    PlaceEntry("Andhra Pradesh", 17.6868, 83.2185, "Andhra Pradesh", True, True, ("andhra pradesh", "ఆంధ్రప్రదేశ్", "आंध्र प्रदेश")),
    PlaceEntry("Odisha", 20.3166, 86.6114, "Odisha", True, True, ("odisha", "orissa", "ଓଡ଼ିଶା", "ओडिशा")),
    PlaceEntry("West Bengal", 21.6266, 87.5074, "West Bengal", True, True, ("west bengal", "পশ্চিমবঙ্গ", "पश्चिम बंगाल")),
    # Major Inland Cities (non-coastal)
    PlaceEntry("Delhi", 28.6139, 77.2090, "Delhi", False, False, ("delhi", "new delhi", "दिल्ली", "દિલ્હી")),
    PlaceEntry("Bengaluru", 12.9716, 77.5946, "Karnataka", False, False, ("bengaluru", "bangalore", "ಬೆಂಗಳೂರು", "बेंगलुरु")),
    PlaceEntry("Hyderabad", 17.3850, 78.4867, "Telangana", False, False, ("hyderabad", "హైదరాబాద్", "हैदराबाद")),
    PlaceEntry("Ahmedabad", 23.0225, 72.5714, "Gujarat", False, False, ("ahmedabad", "અમદાવાદ", "अहमदाबाद")),
    PlaceEntry("Pune", 18.5204, 73.8567, "Maharashtra", False, False, ("pune", "पुणे")),
    PlaceEntry("Jaipur", 26.9124, 75.7873, "Rajasthan", False, False, ("jaipur", "जयपुर")),
)

_COORDS_LABEL_RE = re.compile(r"^\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*$")
_ASCII_ALIAS_RE = re.compile(r"^[a-z0-9\s.-]+$")
_SAME_PLACE_RADIUS_KM = 35.0


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(d_lon / 2) ** 2
    )
    return 2 * r * math.asin(min(1.0, math.sqrt(max(0.0, a))))


def _alias_in_text(alias: str, text_lower: str) -> bool:
    if not alias or not text_lower:
        return False
    if _ASCII_ALIAS_RE.match(alias):
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", text_lower))
    return alias in text_lower


def resolve_selected_place_name(
    selected_lat: float,
    selected_lon: float,
    explicit_label: Optional[str] = None,
    coastal_region: Optional[str] = None,
) -> str:
    """Resolve a human-readable selected place name (e.g. 'Mumbai') from label or coordinates."""
    cleaned = (explicit_label or "").strip()
    if cleaned and not _COORDS_LABEL_RE.match(cleaned):
        return cleaned
    best_place: Optional[PlaceEntry] = None
    best_dist = _SAME_PLACE_RADIUS_KM
    for place in KNOWN_PLACES:
        if place.is_state or not place.is_coastal:
            continue
        dist = _haversine_km(selected_lat, selected_lon, place.lat, place.lon)
        if dist <= best_dist:
            best_dist = dist
            best_place = place
    if best_place:
        return best_place.name
    if coastal_region and coastal_region.strip():
        return coastal_region.strip()
    ns = "N" if selected_lat >= 0 else "S"
    ew = "E" if selected_lon >= 0 else "W"
    return f"{abs(selected_lat):.2f}°{ns}, {abs(selected_lon):.2f}°{ew}"


def detect_other_place(
    english_query: str,
    raw_message: str,
    selected_lat: float,
    selected_lon: float,
    selected_label: Optional[str] = None,
    selected_region: Optional[str] = None,
) -> Optional[Dict[str, object]]:
    """Return a PlaceSwitchSuggestion dict if the user asked about a different place than selected."""
    combined = f"{english_query or ''} {raw_message or ''}".strip().lower()
    if not combined:
        return None

    selected_name = resolve_selected_place_name(
        selected_lat, selected_lon, explicit_label=selected_label, coastal_region=selected_region
    )
    selected_name_lower = selected_name.lower()
    selected_region_lower = (selected_region or "").strip().lower()

    matched_places = []
    for place in KNOWN_PLACES:
        aliases = place.aliases or (place.name.lower(),)
        if any(_alias_in_text(alias.lower(), combined) for alias in aliases):
            matched_places.append(place)

    if not matched_places:
        return None

    # Prefer specific cities/ports over state names when both are mentioned (e.g. "Kochi, Kerala")
    city_matches = [p for p in matched_places if not p.is_state]
    candidates = city_matches if city_matches else matched_places

    def _is_same_as_selected(p: PlaceEntry) -> bool:
        if p.name.lower() in selected_name_lower or selected_name_lower in p.name.lower():
            return True
        if p.is_state:
            if selected_region_lower and (
                p.region.lower() in selected_region_lower
                or selected_region_lower in p.region.lower()
            ):
                return True
            # Also check if any known port in this state is near selected_lat/lon
            for port in KNOWN_PLACES:
                if not port.is_state and port.region.lower() == p.region.lower():
                    if _haversine_km(selected_lat, selected_lon, port.lat, port.lon) <= 120.0:
                        return True
            return False
        return _haversine_km(selected_lat, selected_lon, p.lat, p.lon) <= _SAME_PLACE_RADIUS_KM

    # If the user explicitly mentioned their own selected place, don't block them.
    if any(_is_same_as_selected(p) for p in candidates):
        return None

    target = candidates[0]
    return {
        "selected_place": selected_name,
        "requested_place": target.name,
        "lat": target.lat if target.is_coastal else None,
        "lon": target.lon if target.is_coastal else None,
        "is_coastal": target.is_coastal,
        "region": target.region,
    }


_MISMATCH_TEMPLATES: Dict[str, str] = {
    "en": "I have live data for {selected} only. Switch the place on the map to ask about {requested}.",
    "hi": "मेरे पास केवल {selected} का लाइव डेटा है। {requested} के बारे में पूछने के लिए मानचित्र पर स्थान बदलें।",
    "gu": "મારી પાસે માત્ર {selected} નો લાઇવ ડેટા છે. {requested} વિશે પૂછવા માટે નકશા પર સ્થાન બદલો.",
    "mr": "माझ्याकडे फक्त {selected} चा लाइव्ह डेटा आहे. {requested} बद्दल विचारण्यासाठी नकाशावर स्थान बदला.",
    "ta": "என்னிடம் {selected} க்கான நேரலைத் தரவு மட்டுமே உள்ளது. {requested} பற்றி கேட்க வரைபடத்தில் இடத்தை மாற்றவும்.",
    "te": "నా వద్ద {selected} కు సంబంధించిన లైవ్ డేటా మాత్రమే ఉంది. {requested} గురించి అడగడానికి మ్యాప్‌లో ప్రదేశాన్ని మార్చండి.",
    "ml": "എന്റെ പക്കൽ {selected} നുള്ള തത്സമയ ഡാറ്റ മാത്രമേയുള്ളൂ. {requested} നെക്കുറിച്ച് ചോദിക്കാൻ മാപ്പിൽ സ്ഥലം മാറ്റുക.",
    "bn": "আমার কাছে শুধু {selected}-এর লাইভ ডেটা আছে। {requested} সম্পর্কে জিজ্ঞাসা করতে মানচিত্রে অবস্থান পরিবর্তন করুন।",
    "kn": "ನನ್ನ ಬಳಿ {selected} ನ ಲೈವ್ ಡೇಟಾ ಮಾತ್ರ ಇದೆ. {requested} ಬಗ್ಗೆ ಕೇಳಲು ನಕ್ಷೆಯಲ್ಲಿ ಸ್ಥಳವನ್ನು ಬದಲಾಯಿಸಿ.",
    "or": "ମୋ ପାଖରେ କେବଳ {selected} ର ଲାଇଭ୍ ଡାଟା ଅଛି। {requested} ବିଷୟରେ ପଚାରିବାକୁ ମାନଚିତ୍ରରେ ସ୍ଥାନ ବଦଳାନ୍ତୁ।",
    "pa": "ਮੇਰੇ ਕੋਲ ਸਿਰਫ਼ {selected} ਦਾ ਲਾਈਵ ਡਾਟਾ ਹੈ। {requested} ਬਾਰੇ ਪੁੱਛਣ ਲਈ ਨਕਸ਼ੇ 'ਤੇ ਸਥਾਨ ਬਦਲੋ।",
}


def format_place_mismatch_message(selected_place: str, requested_place: str, lang: str = "en") -> str:
    """Format the honest scope message when a user asks about a non-selected place."""
    code = (lang or "en").strip().lower().split("-")[0].split("_")[0]
    template = _MISMATCH_TEMPLATES.get(code, _MISMATCH_TEMPLATES["en"])
    return template.format(selected=selected_place, requested=requested_place)
