"""Bhashini Multilingual Service for Matsya (powered by ORCA)."""
from collections import OrderedDict
import json
import logging
import os
import re
from threading import Lock
from time import monotonic
from typing import Any, Dict, List, Optional, Tuple
from dotenv import load_dotenv
import httpx
from pydantic import BaseModel, Field

from app.models.agent_models import LanguageIdentificationResult
from app.services.sarvam import (
    SHORT_CODE_TO_SARVAM,
    SarvamLanguageService,
    sarvam_language_service,
)

load_dotenv()

logger = logging.getLogger(__name__)

# Supported Indian Languages mapping (ISO 639-1 / Bhashini language codes)
SUPPORTED_LANGUAGES: Dict[str, str] = {
    "en": "English",
    "hi": "Hindi (हिन्दी)",
    "gu": "Gujarati (ગુજરાતી)",
    "mr": "Marathi (मराठी)",
    "bn": "Bengali (বাংলা)",
    "ta": "Tamil (தமிழ்)",
    "te": "Telugu (తెలుగు)",
    "ml": "Malayalam (മലയാളം)",
    "kn": "Kannada (ಕನ್ನಡ)",
    "or": "Odia (\u0b13\u0b21\u0b3c\u0b3f\u0b06)",
    "pa": "Punjabi (ਪੰਜਾਬੀ)",
    "as": "Assamese (অসমীয়া)",
    "ur": "Urdu (اردو)",
}

# Bhashini / ULCA Service IDs Catalog
BHASHINI_MODELS: Dict[str, Dict[str, str]] = {
    "translation": {
        "indictrans_v2": "ai4bharat/indictrans-v2-all-gpu--t4",
        "iiith_all": "bhashini/iiith/nmt-all",
        "iiith_v1": "Bhashini/IIITH/Trans/V1",
        "iitb": "iitb/trilingual-en_hi_mr-v1-gpu--t4",
        "aukbc": "bhashini/aukbc/disco-nmt",
        "cdac_noida": "bhashini/cdac-noida/nmt",
        "cdac_pune": "bhashini/cdac-pune/nmt",
        "default": "ai4bharat/indictrans-v2-all-gpu--t4",
    },
    "asr": {
        "multilingual": "bhashini/ai4bharat/conformer-multilingual-asr",
        "indo_aryan": "ai4bharat/conformer-multilingual-indo_aryan-gpu--t4",
        "dravidian": "ai4bharat/conformer-multilingual-dravidian-gpu--t4",
        "whisper_en": "ai4bharat/whisper-medium-en--gpu--t4",
        "hindi": "ai4bharat/conformer-hi-gpu--t4",
        "iitm_dravidian": "bhashini/iitm/asr-dravidian--gpu--t4",
        "iitm_indoaryan": "bhashini/iitm/asr-indoaryan--gpu--t4",
        "default": "bhashini/ai4bharat/conformer-multilingual-asr",
    },
    "tts": {
        "iitm": "Bhashini/IITM/TTS",
        "coqui_dravidian": "ai4bharat/indic-tts-coqui-dravidian-gpu--t4",
        "coqui_indo_aryan": "ai4bharat/indic-tts-coqui-indo_aryan-gpu--t4",
        "coqui_misc": "ai4bharat/indic-tts-coqui-misc-gpu--t4",
        "iisc": "Bhashini/IISC/TTS",
        "default": "Bhashini/IITM/TTS",
    },
    "text_lang_detection": {
        "all": "bhashini/indic-lang-detection-all",
        "iiith": "bhashini/iiiith/indic-lang-detection-all",
        "tld": "bhashini/indic/tld",
        "default": "bhashini/indic-lang-detection-all",
    },
}

# Maritime domain keywords for heuristic language identification and fallback translations
MARITIME_TRANSLATIONS: Dict[str, Dict[str, str]] = {
    "gu": {
        "Operational Advisory": "ઓપરેશનલ સલાહ",
        "Operational Recommendations": "ઓપરેશનલ ભલામણો",
        "Action Directive": "સક્રિય નિર્દેશ",
        "Supporting Telemetry": "સહાયક ડેટા",
        "Supporting Evidence": "સહાયક પુરાવા",
        "Step-by-Step Deductive Reasoning": "તાર્કિક વિશ્લેષણ",
        "Conditions are SAFE for navigation and fishing": "દરિયામાં જવું અને માછીમારી કરવી સુરક્ષિત છે",
        "CONDITIONS ARE GENERALLY SAFE FOR FISHING & SAILING": "દરિયામાં માછીમારી અને બોટ ચલાવવા માટે સ્થિતિ સામાન્ય રીતે સુરક્ષિત છે",
        "CAUTION ADVISED — MONITOR EVOLVING WEATHER": "સાવચેતી રાખવાની સલાહ — હવામાન પર નજર રાખો",
        "CAUTION ADVISED": "સાવચેતી રાખવી જરૂરી છે",
        "UNSAFE FOR NAVIGATION — POSTPONE DEPARTURE": "નેવિગેશન માટે અસુરક્ષિત — પ્રસ્થાન મુલતવી રાખો",
        "Sea conditions are UNSAFE": "દરિયાઈ સ્થિતિ જોખમી / અસુરક્ષિત છે",
        "Nearby Potential Fishing Zones (PFZ)": "નજીકના સંભવિત માછીમારી વિસ્તારો (PFZ)",
        "Potential Fishing Zones (PFZ)": "સંભવિત માછીમારી વિસ્તારો (PFZ)",
        "Potential Fishing Zone": "સંભવિત માછીમારી વિસ્તાર",
        "Due to hazardous marine conditions, traveling to fishing zones is not recommended at this time.": "જોખમી દરિયાઈ સ્થિતિને કારણે હાલમાં માછીમારી વિસ્તારોમાં જવાની ભલામણ કરવામાં આવતી નથી.",
        "Marine Meteorological & Sea State Telemetry": "દરિયાઈ હવામાન અને સમુદ્ર સ્થિતિ ટેલિમેટ્રી",
        "Current Coastal Conditions": "વર્તમાન દરિયાકાંઠાની સ્થિતિ",
        "Current Wind Conditions": "વર્તમાન પવનની સ્થિતિ",
        "Current Wave & Sea State": "વર્તમાન મોજાં અને દરિયાની સ્થિતિ",
        "Tide, Weather & Coastal Ocean Conditions": "ભરતી-ઓટ, હવામાન અને દરિયાઈ પરિસ્થિતિ",
        "Sea Surface Temperature (SST) Telemetry": "સમુદ્ર સપાટીનું તાપમાન (SST) ટેલિમેટ્રી",
        "Recommended Safe Navigation Route": "ભલામણ કરેલ સુરક્ષિત નેવિગેશન માર્ગ",
        "Prohibited & High-Risk Marine Zones": "પ્રતિબંધિત અને ઉચ્ચ જોખમ ધરાવતા દરિયાઈ વિસ્તારો",
        "Official Maritime Search & Rescue (SAR) Contacts": "સત્તાવાર દરિયાઈ શોધ અને બચાવ (SAR) સંપર્કો",
        "Government Schemes & Financial Assistance": "સરકારી યોજનાઓ અને આર્થિક સહાય",
        "Recommended Precautions": "ભલામણ કરેલ સાવચેતીઓ",
        "Operational Directive": "ઓપરેશનલ નિર્દેશ",
        "Operational Advice": "ઓપરેશનલ સલાહ",
        "Significant Wave Height": "નોંધપાત્ર મોજાંઓની ઊંચાઈ",
        "Wave Height": "મોજાંઓની ઊંચાઈ",
        "Wind Speed & Direction": "પવનની ઝડપ અને દિશા",
        "Wind Speed": "પવનની ગતિ",
        "Wind Direction": "પવનની દિશા",
        "Sea Surface Temperature": "સમુદ્ર સપાટીનું તાપમાન",
        "Tidal Forecast": "ભરતી-ઓટની આગાહી",
        "High Tide": "મોટી ભરતી",
        "Low Tide": "ઓટ",
        "Visibility": "દૃશ્યતા",
        "Forecast Time": "આગાહી સમય",
        "Forecast": "હવામાન આગાહી",
        "Temperature": "તાપમાન",
        "Blowing from": "તરફથી ફૂંકાય છે",
        "Distance": "અંતર",
        "Depth": "ઊંડાઈ",
        "Bearing": "દિશામાન",
        "Species": "પ્રજાતિઓ",
        "Target Species": "મુખ્ય માછલીઓ",
        "Indian Coast Guard": "ભારતીય કોસ્ટ ગાર્ડ",
        "Coastal Security Police": "કોસ્ટલ સિક્યુરિટી પોલીસ",
        "National Emergency": "રાષ્ટ્રીય કટોકટી",
        "Channel 16": "ચેનલ ૧૬",
        "weather": "હવામાન",
        "safe": "સુરક્ષિત",
        "unsafe": "અસુરક્ષિત",
        "caution": "સાવચેતી",
        "Safe": "સુરક્ષિત",
        "Unsafe": "અસુરક્ષિત",
        "Caution": "સાવચેતી",
        "SAFE": "સુરક્ષિત",
        "UNSAFE": "અસુરક્ષિત",
        "CAUTION": "સાવચેતી",
        "Direction": "દિશા",
        "Assessment": "મૂલ્યાંકન",
        "Conditions": "પરિસ્થિતિ",
        "Fisherman": "માછીમાર",
        "Fishermen": "માછીમારો",
        "Fishing": "માછીમારી",
        "Fish": "માછલી",
        "Sea": "દરિયો",
        "Ocean": "સમુદ્ર",
        "Coast": "કાંઠો",
        "Port": "બંદર",
        "Harbor": "બંદર",
        "Water": "પાણી",
        "Wave": "મોજું",
        "Waves": "મોજાં",
        "Wind": "પવન",
        "North": "ઉત્તર",
        "South": "દક્ષિણ",
        "East": "પૂર્વ",
        "West": "પશ્ચિમ",
        "North-East": "ઉત્તર-પૂર્વ",
        "South-East": "દક્ષિણ-પૂર્વ",
        "North-West": "ઉત્તર-પશ્ચિમ",
        "South-West": "દક્ષિણ-પશ્ચિમ",
        "Tomorrow": "કાલે",
        "Today": "આજે",
    },
    "hi": {
        "Operational Advisory": "परिचालन सलाह",
        "Operational Recommendations": "परिचालन सिफारिशें",
        "Action Directive": "सक्रिय निर्देश",
        "Supporting Telemetry": "सहायक टेलीमेट्री",
        "Supporting Evidence": "सहायक साक्ष्य",
        "Step-by-Step Deductive Reasoning": "चरण-दर-चरण तार्किक विश्लेषण",
        "Conditions are SAFE for navigation and fishing": "समुद्र में नौकायन और मछली पकड़ना सुरक्षित है",
        "CONDITIONS ARE GENERALLY SAFE FOR FISHING & SAILING": "मछली पकड़ने और नौकायन के लिए परिस्थितियाँ सामान्य रूप से सुरक्षित हैं",
        "CAUTION ADVISED — MONITOR EVOLVING WEATHER": "सावधानी की सलाह — मौसम पर नजर रखें",
        "CAUTION ADVISED": "सावधानी बरतने की सलाह दी जाती है",
        "UNSAFE FOR NAVIGATION — POSTPONE DEPARTURE": "नौवहन के लिए असुरक्षित — यात्रा स्थगित करें",
        "Sea conditions are UNSAFE": "समुद्री स्थितियाँ असुरक्षित हैं",
        "Nearby Potential Fishing Zones (PFZ)": "निकटतम संभावित मत्स्य क्षेत्र (PFZ)",
        "Potential Fishing Zones (PFZ)": "संभावित मत्स्य क्षेत्र (PFZ)",
        "Potential Fishing Zone": "संभावित मत्स्य क्षेत्र",
        "Due to hazardous marine conditions, traveling to fishing zones is not recommended at this time.": "खतरनाक समुद्री परिस्थितियों के कारण वर्तमान में मछली पकड़ने के क्षेत्रों में जाने की सलाह नहीं दी जाती है।",
        "Marine Meteorological & Sea State Telemetry": "समुद्री मौसम और समुद्र स्थिति टेलीमेट्री",
        "Current Coastal Conditions": "वर्तमान तटीय स्थिति",
        "Current Wind Conditions": "वर्तमान हवा की स्थिति",
        "Current Wave & Sea State": "वर्तमान लहरें और समुद्र की स्थिति",
        "Tide, Weather & Coastal Ocean Conditions": "ज्वार-भाटा, मौसम और तटीय समुद्री स्थितियाँ",
        "Sea Surface Temperature (SST) Telemetry": "समुद्र की सतह का तापमान (SST) टेलीमेट्री",
        "Recommended Safe Navigation Route": "अनुशंसित सुरक्षित नेविगेशन मार्ग",
        "Prohibited & High-Risk Marine Zones": "प्रतिबंधित और उच्च जोखिम वाले समुद्री क्षेत्र",
        "Official Maritime Search & Rescue (SAR) Contacts": "आधिकारिक समुद्री खोज और बचाव (SAR) संपर्क",
        "Government Schemes & Financial Assistance": "सरकारी योजनाएं और वित्तीय सहायता",
        "Recommended Precautions": "अनुशंसित सावधानियां",
        "Operational Directive": "परिचालन निर्देश",
        "Operational Advice": "परिचालन सलाह",
        "Significant Wave Height": "महत्वपूर्ण लहर ऊंचाई",
        "Wave Height": "तरंग ऊंचाई",
        "Wind Speed & Direction": "हवा की गति और दिशा",
        "Wind Speed": "हवा की गति",
        "Wind Direction": "हवा की दिशा",
        "Sea Surface Temperature": "समुद्र की सतह का तापमान",
        "Tidal Forecast": "ज्वार-भाटा पूर्वानुमान",
        "High Tide": "उच्च ज्वार",
        "Low Tide": "निम्न ज्वार",
        "Visibility": "दृश्यता",
        "Forecast Time": "पूर्वानुमान समय",
        "Forecast": "पूर्वानुमान",
        "Temperature": "तापमान",
        "Blowing from": "की ओर से बह रही है",
        "Distance": "दूरी",
        "Depth": "गहराई",
        "Bearing": "दिशा कोण",
        "Species": "प्रजातियां",
        "Target Species": "प्रमुख मछलियां",
        "Indian Coast Guard": "भारतीय तटरक्षक बल (Coast Guard)",
        "Coastal Security Police": "तटीय सुरक्षा पुलिस",
        "National Emergency": "राष्ट्रीय आपातकालीन सेवा",
        "Channel 16": "चैनल 16",
        "weather": "मौसम",
        "safe": "सुरक्षित",
        "unsafe": "असुरक्षित",
        "caution": "सावधानी",
        "Safe": "सुरक्षित",
        "Unsafe": "असुरक्षित",
        "Caution": "सावधानी",
        "SAFE": "सुरक्षित",
        "UNSAFE": "असुरक्षित",
        "CAUTION": "सावधानी",
        "Direction": "दिशा",
        "Assessment": "मूल्यांकन",
        "Conditions": "परिस्थितियाँ",
        "Fisherman": "मछुआरा",
        "Fishermen": "मछुआरों",
        "Fishing": "मछली पकड़ना",
        "Fish": "मछली",
        "Sea": "समुद्र",
        "Ocean": "महासागर",
        "Coast": "तट",
        "Port": "बंदरगाह",
        "Harbor": "हार्बर",
        "Water": "पानी",
        "Wave": "लहर",
        "Waves": "लहरें",
        "Wind": "हवा",
        "North": "उत्तर",
        "South": "दक्षिण",
        "East": "पूर्व",
        "West": "पश्चिम",
        "North-East": "उत्तर-पूर्व",
        "South-East": "दक्षिण-पूर्व",
        "North-West": "उत्तर-पश्चिम",
        "South-West": "दक्षिण-पश्चिम",
        "Tomorrow": "कल",
        "Today": "आज",
    },
    "mr": {
        "Operational Advisory": "कार्यकारी सल्ला",
        "Operational Recommendations": "कार्यकारी शिफारसी",
        "Action Directive": "कृती निर्देश",
        "Supporting Telemetry": "सहाय्यक डेटा",
        "Supporting Evidence": "सहाय्यक पुरावे",
        "Step-by-Step Deductive Reasoning": "तार्किक विश्लेषण",
        "Conditions are SAFE for navigation and fishing": "नौकानयन आणि मासेमारीसाठी परिस्थिती सुरक्षित आहे",
        "CONDITIONS ARE GENERALLY SAFE FOR FISHING & SAILING": "मासेमारी आणि नौकानयनासाठी परिस्थिती सामान्यतः सुरक्षित आहे",
        "CAUTION ADVISED — MONITOR EVOLVING WEATHER": "सावधगिरीचा सल्ला — बदलत्या हवामानावर लक्ष ठेवा",
        "CAUTION ADVISED": "सावधगिरीचा इशारा",
        "UNSAFE FOR NAVIGATION — POSTPONE DEPARTURE": "नौकानयनासाठी असुरक्षित — प्रवास पुढे ढकला",
        "Sea conditions are UNSAFE": "सागरी परिस्थिती असुरक्षित आहे",
        "Nearby Potential Fishing Zones (PFZ)": "जवळचे संभाव्य मासेमारी क्षेत्र (PFZ)",
        "Potential Fishing Zones (PFZ)": "संभाव्य मासेमारी क्षेत्र (PFZ)",
        "Current Coastal Conditions": "सध्याची किनारपट्टीची परिस्थिती",
        "Current Wind Conditions": "सध्याची वाऱ्याची परिस्थिती",
        "Current Wave & Sea State": "सध्याच्या लाटा आणि समुद्राची स्थिती",
        "Recommended Precautions": "शिफारस केलेल्या सावधगिरीच्या उपाययोजना",
        "Wave Height": "लाटांची उंची",
        "Wind Speed": "वाऱ्याचा वेग",
        "Sea Surface Temperature": "समुद्राच्या पृष्ठभागाचे तापमान",
        "Tidal Forecast": "भरती-ओहोटीचा अंदाज",
        "High Tide": "भरती",
        "Low Tide": "ओहोटी",
        "Visibility": "दृश्यमानता",
        "Forecast": "हवामान अंदाज",
    },
    "ta": {
        "Operational Advisory": "செயல்பாட்டு ஆலோசனை",
        "Operational Recommendations": "செயல்பாட்டு பரிந்துரைகள்",
        "Action Directive": "செயல் உத்தரவு",
        "Conditions are SAFE for navigation and fishing": "கடற்பயணம் மற்றும் மீன்பிடிக்க நிலைமை பாதுகாப்பானது",
        "CONDITIONS ARE GENERALLY SAFE FOR FISHING & SAILING": "மீன்பிடித்தல் மற்றும் படகு இயக்க நிலைமை பொதுவாக பாதுகாப்பானது",
        "CAUTION ADVISED — MONITOR EVOLVING WEATHER": "எச்சரிக்கை தேவை — வானிலை மாற்றங்களை கண்காணிக்கவும்",
        "CAUTION ADVISED": "எச்சரிக்கை தேவை",
        "UNSAFE FOR NAVIGATION — POSTPONE DEPARTURE": "பயணத்திற்கு பாதுகாப்பற்றது — பயணத்தை ஒத்திவைக்கவும்",
        "Sea conditions are UNSAFE": "கடல் நிலைமைகள் பாதுகாப்பற்றவை",
        "Nearby Potential Fishing Zones (PFZ)": "அருகிலுள்ள சாத்தியமான மீன்பிடி மண்டலங்கள் (PFZ)",
        "Potential Fishing Zones (PFZ)": "சாத்தியமான மீன்பிடி மண்டலங்கள் (PFZ)",
        "Current Coastal Conditions": "தற்போதைய கடலோர நிலைமைகள்",
        "Current Wind Conditions": "தற்போதைய காற்றின் நிலைமை",
        "Current Wave & Sea State": "தற்போதைய அலை மற்றும் கடல் நிலை",
        "Wave Height": "அலை உயரம்",
        "Wind Speed": "காற்றின் வேகம்",
        "Sea Surface Temperature": "கடல் மேற்பரப்பு வெப்பநிலை",
        "Tidal Forecast": "அலை நேர முன்னறிவிப்பு",
        "High Tide": "உயர் அலை",
        "Low Tide": "தாழ் அலை",
        "Visibility": "பார்வைத்திறன்",
    },
    "te": {
        "Operational Advisory": "కార్యాచరణ సలహా",
        "Operational Recommendations": "కార్యాచరణ సిఫార్సులు",
        "Conditions are SAFE for navigation and fishing": "సముద్ర ప్రయాణం మరియు చేపల వేటకు పరిస్థితులు సురక్షితం",
        "CONDITIONS ARE GENERALLY SAFE FOR FISHING & SAILING": "చేపల వేట మరియు ప్రయాణానికి పరిస్థితులు సాధారణంగా సురక్షితం",
        "CAUTION ADVISED": "జాగ్రత్త అవసరం",
        "UNSAFE FOR NAVIGATION — POSTPONE DEPARTURE": "ప్రయాణానికి సురక్షితం కాదు — ప్రయాణం వాయిదా వేయండి",
        "Sea conditions are UNSAFE": "సముద్ర పరిస్థితులు ప్రమాదకరమైనవి",
        "Nearby Potential Fishing Zones (PFZ)": "సమీప చేపల వేట ప్రాంతాలు (PFZ)",
        "Potential Fishing Zones (PFZ)": "చేపల వేట ప్రాంతాలు (PFZ)",
        "Current Coastal Conditions": "ప్రస్తుత తీరప్రాంత పరిస్థితులు",
        "Wave Height": "అలల ఎత్తు",
        "Wind Speed": "గాలి వేగం",
        "Sea Surface Temperature": "సముద్ర ఉపరితల ఉష్ణోగ్రత",
        "High Tide": "ఆటు",
        "Low Tide": "పోటు",
    },
    "ml": {
        "Operational Advisory": "ഓപ്പറേഷൻ നിർദ്ദേശം",
        "Operational Recommendations": "പ്രവർത്തന ശുപാർശകൾ",
        "Conditions are SAFE for navigation and fishing": "യാത്രയ്ക്കും മത്സ്യബന്ധനത്തിനും അനുകൂലമായ സാഹചര്യമാണ്",
        "CONDITIONS ARE GENERALLY SAFE FOR FISHING & SAILING": "മത്സ്യബന്ധനത്തിനും യാത്രയ്ക്കും കടൽ പൊതുവെ സുരക്ഷിതമാണ്",
        "CAUTION ADVISED": "ജാഗ്രതാ നിർദ്ദേശം",
        "UNSAFE FOR NAVIGATION — POSTPONE DEPARTURE": "യാത്രയ്ക്ക് അനുയോജ്യമല്ല — യാത്ര മാറ്റിവെയ്ക്കുക",
        "Sea conditions are UNSAFE": "കടൽ പ്രക്ഷുബ്ധവും സുരക്ഷിതമല്ലാത്തതുമാണ്",
        "Nearby Potential Fishing Zones (PFZ)": "അടുത്തുള്ള മത്സ്യബന്ധന മേഖലകൾ (PFZ)",
        "Potential Fishing Zones (PFZ)": "മത്സ്യബന്ധന മേഖലകൾ (PFZ)",
        "Current Coastal Conditions": "നിലവിലെ തീരദേശ സാഹചര്യം",
        "Wave Height": "തിരമാല ഉയരം",
        "Wind Speed": "കാറ്റിന്റെ വേഗത",
        "High Tide": "വേലിയേറ്റം",
        "Low Tide": "വേലിയിറക്കം",
    },
    "bn": {
        "Operational Advisory": "কার্যকরী পরামর্শ",
        "Operational Recommendations": "কার্যকরী সুপারিশ",
        "Conditions are SAFE for navigation and fishing": "নৌচালন ও মাছ ধরার জন্য পরিস্থিতি নিরাপদ",
        "CONDITIONS ARE GENERALLY SAFE FOR FISHING & SAILING": "মাছ ধরা ও নৌচালনার জন্য পরিস্থিতি সাধারণত নিরাপদ",
        "CAUTION ADVISED": "সতর্কতা প্রয়োজন",
        "UNSAFE FOR NAVIGATION — POSTPONE DEPARTURE": "নৌচালনার জন্য অনিরাপদ — যাত্রা স্থগিত রাখুন",
        "Sea conditions are UNSAFE": "সমুদ্রের অবস্থা অনিরাপদ",
        "Nearby Potential Fishing Zones (PFZ)": "নিকটবর্তী সম্ভাব্য মাছ ধরার অঞ্চল (PFZ)",
        "Potential Fishing Zones (PFZ)": "সম্ভাব্য মাছ ধরার অঞ্চল (PFZ)",
        "Current Coastal Conditions": "বর্তমান উপকূলীয় পরিস্থিতি",
        "Wave Height": "ঢেউয়ের উচ্চতা",
        "Wind Speed": "বাতাসের গতিবেগ",
        "High Tide": "জোয়ার",
        "Low Tide": "ভাটা",
    },
}


# Lexicons for high-accuracy Romanized Indian Language and Code-Mixing detection
ROMANIZED_INDIC_LEXICONS: Dict[str, Dict[str, Any]] = {
    "hi": {
        "words": {
            "kya", "kal", "aaj", "aane", "jaana", "ja", "sakta", "sakti", "sakte", "hoon", "hun", "hai", "hain",
            "kitna", "kitni", "kitne", "kaisa", "kaisi", "kaise", "rahega", "rahegi", "rahenge", "machhli", "machli",
            "pakadne", "samundar", "samandar", "hawa", "leher", "leherein", "lahar", "lahare", "toofan", "tufan", "bijli",
            "barish", "surakshit", "kharab", "khatra", "paas", "kahan", "kidhar", "bataye", "batao", "kaunsa",
            "kaunsi", "hoga", "hogi", "chalo", "bolo", "mujhe", "kripya", "jaldi", "meri", "mera", "hamaare", "karna",
            "karne", "jaau", "jaunga", "jaungi", "karega", "rakhna", "dekho", "bataiye", "pata", "nazar", "aage",
            "raat", "subah", "shaam", "dopahar", "hawaa", "paani", "kashti", "nauka", "machhuara", "machhuare", "machhuaron",
            "dariya", "samudra", "machhi", "bahar", "nikal", "saku", "sakenge", "baat", "bata"
        },
        "script": "Deva",
        "name": "Hindi (हिन्दी)",
    },
    "gu": {
        "words": {
            "shu", "su", "hu", "hun", "tame", "aaje", "kale", "javu", "javanu", "java", "shakay", "shake", "shaku",
            "che", "chhe", "cho", "chho", "ketlo", "ketli", "ketlu", "ketla", "kevu", "kevi", "kevo", "pavan",
            "moja", "moju", "mojan", "machhimari", "machhi", "daryo", "daryama", "daryani", "vadholu", "vavazodu", "vavazodun",
            "vijli", "surakshit", "salamati", "salamat", "kyan", "kyo", "kai", "batavo", "najeek", "najik", "dur",
            "maru", "tamaru", "ahiya", "tya", "hove", "karvu", "karva", "matsya", "vistar", "sahay", "bhavishya", "sthiti",
            "savaar", "saanje", "bapore", "paani", "hodi", "machhimaro", "sarhad", "kathe", "dariya", "dariyama", "javay",
            "aavtikaale", "shakya", "nathi", "aave", "haji", "jase"
        },
        "script": "Gujr",
        "name": "Gujarati (ગુજરાતી)",
    },
    "mr": {
        "words": {
            "kay", "mi", "udya", "aaj", "jau", "jaau", "shakto", "shakte", "shakto ka", "aahe", "aahet", "kiti",
            "kasa", "kasi", "kase", "mase", "masemari", "samudra", "samudrat", "samudrachi", "wara", "vara", "lata",
            "laata", "wadal", "vadal", "vij", "surakshit", "kuthe", "kontha", "sanga", "mahiti", "dya", "kadhi",
            "asel", "hoti", "kara", "karaycha", "naka", "kinaryavar", "bhag", "sakal", "sandhyakal", "nauka",
            "jata", "yeil", "kaay", "nahit", "aamhi", "madat"
        },
        "script": "Deva",
        "name": "Marathi (मराठी)",
    },
    "ta": {
        "words": {
            "enna", "naan", "naalai", "indru", "poga", "pogalama", "mudiyuma", "irukkum", "irukku", "evvalavu", "eppadi",
            "meen", "meenpidi", "meenpidikka", "kadal", "kaatru", "alai", "alaigal", "puyal", "paadhukaappu", "enga",
            "sollu", "sollunga", "epdi", "illai", "aabathu", "thooram", "edam", "kalai", "maala", "kadarkarai",
            "pathukappu", "padagu", "kaalai"
        },
        "script": "Taml",
        "name": "Tamil (தமிழ்)",
    },
    "te": {
        "words": {
            "emi", "nenu", "repu", "eeroju", "vellacha", "vellocha", "undi", "unnadi", "entha", "ela", "chepala",
            "chepalu", "samudhram", "samudramlo", "gaali", "alalu", "thufanu", "surakshitam", "ekkada", "cheppandi",
            "epudu", "kaadu", "pramaadam", "duram", "chotu", "udayam", "saayanthram", "padava", "vellavacha", "cheppandi"
        },
        "script": "Telu",
        "name": "Telugu (తెలుగు)",
    },
    "ml": {
        "words": {
            "entha", "njan", "naale", "innu", "pokan", "pokamo", "pattumo", "aano", "ethra", "engane", "meen",
            "meenpidutham", "kadal", "kadallekku", "kaattu", "thiramala", "chuzhalikkaattu", "surakshitham", "evide",
            "parayu", "parayamo", "undo", "illa", "apakatam", "dooram", "sthanam", "ravile", "vaikitter", "vallam",
            "kadapurath"
        },
        "script": "Mlym",
        "name": "Malayalam (മലയാളം)",
    },
    "bn": {
        "words": {
            "ki", "ami", "kaal", "aaj", "jete", "pari", "parbo", "aache", "koto", "kemon", "maach", "dhorar",
            "shomudro", "shomudre", "hawa", "dheu", "jhor", "bipod", "kothay", "bolo", "bolun", "hobe", "na",
            "durrotto", "jaiga", "shokal", "shondha", "nouka", "jaowa", "jabe"
        },
        "script": "Beng",
        "name": "Bengali (বাংলা)",
    },
    "kn": {
        "words": {
            "enu", "naanu", "naale", "ivathu", "hogabahuda", "hogalu", "ide", "idhe", "eshtu", "hege", "meenu",
            "meenugarike", "samudra", "samudradalli", "gaali", "ale", "alegalu", "birusali", "surakshita", "elli",
            "heli", "beku", "illa", "apaya", "doora", "sthala", "belagge", "sanje", "doni"
        },
        "script": "Knda",
        "name": "Kannada (ಕನ್ನಡ)",
    },
    "or": {
        "words": {
            "kana", "mu", "kali", "aaji", "jaipariba", "jaibi", "achhi", "kete", "kemiti", "machha",
            "dhariba", "samudra", "samudrare", "pabana", "dheu", "bhatya", "bipajjanka", "kouthi",
            "kuhantu", "heba", "nahin", "dura", "sthana", "sakala", "sandhya", "danga"
        },
        "script": "Orya",
        "name": "Odia (ଓଡ଼ିଆ)",
    },
    "pa": {
        "words": {
            "ki", "kal", "ajj", "jaa", "sakda", "sakde", "haan", "hai", "kinna", "kiven", "machhi",
            "fadna", "samundar", "hawa", "lehran", "toofan", "surakshit", "kithe", "dasso", "hovega", "naal",
            "thaan", "sawere", "shaam", "kisti", "bera"
        },
        "script": "Guru",
        "name": "Punjabi (ਪੰਜਾਬੀ)",
    },
}


def detect_romanized_indic(text: str) -> Optional[Tuple[str, str, str]]:
    """
    Detects whether an ASCII/Latin string is Romanized Indic text (Hindi, Gujarati, Marathi, etc.)
    or mixed code-switching, returning (short_code, script_code, language_name).
    """
    if not text:
        return None
    
    tokens = re.findall(r"\b[a-zA-Z']+\b", text.lower())
    if not tokens:
        return None

    scores: Dict[str, float] = {lang: 0.0 for lang in ROMANIZED_INDIC_LEXICONS}

    # Distinctive grammatical markers with higher weights
    unique_markers = {
        "gu": {"che", "chhe", "cho", "chho", "aaje", "kale", "shaku", "shakay", "machhimari", "vistar", "daryo", "dariya", "daryama", "vadholu", "vavazodu", "vatavaran", "ketlo", "ketli"},
        "hi": {"hai", "hain", "kaisa", "kaisi", "kaise", "rahega", "rahegi", "rahenge", "machhli", "pakadne", "sakta", "sakte", "sakti", "hoon", "samundar", "lahar", "lahare"},
        "mr": {"aahe", "aahet", "kasa", "kasi", "kase", "masemari", "samudrat", "vara", "lata", "kuthe", "sanga", "shakto", "shakte"},
        "ta": {"irukku", "irukkum", "meenpidi", "meenpidikka", "kaatru", "alai", "alaigal", "puyal", "enga", "sollunga", "pogalama"},
        "te": {"unnadi", "undi", "chepala", "chepalu", "alalu", "thufanu", "ekkada", "cheppandi", "vellavacha"},
        "ml": {"aano", "undo", "meenpidutham", "thiramala", "chuzhalikkaattu", "evide", "parayamo", "pokamo"},
        "bn": {"aache", "dhorar", "shomudro", "shomudre", "dheu", "jhor", "kothay", "bolun", "jabe"},
        "kn": {"idhe", "ide", "meenugarike", "samudradalli", "alegalu", "birusali", "elli", "heli", "hogabahuda"},
        "or": {"achhi", "dhariba", "samudrare", "pabana", "bipajjanka", "kouthi", "kuhantu"},
        "pa": {"hovega", "machhi", "fadna", "lehran", "toofan", "kithe", "dasso", "sakda", "sakde"},
    }

    for token in tokens:
        for lang, data in ROMANIZED_INDIC_LEXICONS.items():
            if token in data["words"]:
                # Award 2.0 points for unique grammar markers, 1.0 for general vocab
                weight = 2.0 if (lang in unique_markers and token in unique_markers[lang]) else 1.0
                scores[lang] += weight

    best_lang, best_score = max(scores.items(), key=lambda x: x[1])

    # Threshold: at least 1 distinct Indic grammar/vocabulary marker in short queries, or 1.5 in longer queries
    required_score = 1.0 if len(tokens) <= 5 else 1.5
    if best_score >= required_score:
        data = ROMANIZED_INDIC_LEXICONS[best_lang]
        return best_lang, data["script"], data["name"]

    return None


class QueryLanguageDecision(BaseModel):
    original_transcript: str
    detected_languages: List[str] = Field(default_factory=list)
    dominant_language: str = "en"
    response_language: str = "en"
    english_normalized_query: str = ""
    language_confidence: float = 1.0
    transcription_provider: str = "typed"
    fallback_used: bool = False


LANGUAGE_NAME_TO_CODE: Dict[str, str] = {
    "gujarati": "gu", "gujrati": "gu", "ગુજરાતી": "gu",
    "hindi": "hi", "हिंदी": "hi", "हिन्दी": "hi",
    "marathi": "mr", "मराठी": "mr",
    "tamil": "ta", "தமிழ்": "ta",
    "telugu": "te", "తెలుగు": "te",
    "bengali": "bn", "বাংলা": "bn",
    "malayalam": "ml", "മലയാളം": "ml",
    "kannada": "kn", "ಕನ್ನಡ": "kn",
    "odia": "or", "oriya": "or", "ଓଡ଼ିଆ": "or",
    "punjabi": "pa", "ਪੰਜਾਬੀ": "pa",
    "english": "en", "अंग्रेजी": "en", "અંગ્રેજી": "en",
}

EXPLICIT_INSTRUCTION_REGEX = re.compile(
    r'(?:(?:answer|reply|respond|speak|tell\s+me|write|explain)\s+(?:to\s+me\s+)?in\s+([a-zA-Z]+)|in\s+([a-zA-Z]+)\s+please|\b([a-zA-Z]+)\s+(?:language|only)\b)',
    re.IGNORECASE,
)

INDIC_EXPLICIT_PATTERNS = [
    (re.compile(r'ગુજરાતીમાં'), 'gu'),
    (re.compile(r'हिंदी\s*में|हिन्दी\s*में'), 'hi'),
    (re.compile(r'मराठीत|मराठी\s*मध्ये'), 'mr'),
    (re.compile(r'தமிழில்'), 'ta'),
    (re.compile(r'తెలుగులో'), 'te'),
    (re.compile(r'বাংলায়'), 'bn'),
    (re.compile(r'മലയാളത്തിൽ'), 'ml'),
    (re.compile(r'ಕನ್ನಡದಲ್ಲಿ'), 'kn'),
    (re.compile(r'ଓଡ଼ିଆରେ'), 'or'),
]

GREETINGS_PATTERN = re.compile(
    r'^(hi+|hello+|hey+|good\s+(morning|afternoon|evening)|how\s+are\s+you|kem\s+cho|namaste+|namaskar+|pranam+|suprabhat+|sat\s+sri\s+akal+|aadab+|vanakkam+|namaskaram+|namaskara|ok+|okay|thanks+|thank\s+you|dhanyawad+|shukriya+|aabhar+)\b',
    re.IGNORECASE,
)

INDIC_GREETINGS = {
    'કેમ છો', 'નમસ્તે', 'નમસ્કાર', 'હેલો', 'હાય', 'સુપ્રભાત',
    'नमस्ते', 'नमस्कार', 'हेलो', 'हाय', 'प्रणाम', 'सुप्रभात', 'कैसे हो', 'कैसे हैं',
    'வணக்கம்', 'నమస్కారం', 'നമസ്കാരം', 'ನಮಸ್ಕಾರ', 'নমস্কার', 'ନମସ୍କାର',
}


def is_greeting_segment(text: str) -> bool:
    t = text.strip()
    t_clean = re.sub(r'[^\w\s]', '', t.lower()).strip()
    if not t_clean:
        return True
    if t in INDIC_GREETINGS or t_clean in INDIC_GREETINGS:
        return True
    if GREETINGS_PATTERN.match(t_clean):
        tokens = t_clean.split()
        if len(tokens) <= 5:
            return True
    return False


def find_explicit_instruction(text: str) -> Optional[str]:
    for pattern, lang in INDIC_EXPLICIT_PATTERNS:
        if pattern.search(text):
            return lang
    m = EXPLICIT_INSTRUCTION_REGEX.search(text)
    if m:
        for group in m.groups():
            if group and group.lower() in LANGUAGE_NAME_TO_CODE:
                return LANGUAGE_NAME_TO_CODE[group.lower()]
    return None


class BhashiniService:
    """
    Bhashini Multilingual Service Layer.
    
    Implements:
    - Pipeline Configuration & Model Discovery (MeitY ULCA APIs)
    - Compute Pipeline Execution (NMT Translation & Language Detection)
    - Session-based conversation language caching
    - High-fidelity Gemini / Maritime Rule fallback engines
    """

    def __init__(self, sarvam_service: Optional[SarvamLanguageService] = None):
        self.sarvam_service = sarvam_service or sarvam_language_service
        self.user_id = os.getenv("BHASHINI_USER_ID", "").strip()
        self.api_key = (
            os.getenv("BHASHINI_API_KEY", "").strip()
            or os.getenv("ULCA_API_KEY", "").strip()
        )
        self.inference_api_key = os.getenv("BHASHINI_INFERENCE_API_KEY", "").strip()
        self.pipeline_id = os.getenv("BHASHINI_PIPELINE_ID", "64392f96daac500b55c543d6").strip()

        self.pipeline_config_url = (
            "https://meity-auth.ulcacontrib.org/ulca/apis/v0/model/getModelsPipeline"
        )
        
        # Bounded pipeline response cache with TTL: (source_lang, target_lang) -> (stored_at, config)
        self._pipeline_cache: OrderedDict = OrderedDict()
        self._pipeline_cache_ttl = 3600.0
        self._pipeline_cache_max = 128

        # Bounded in-memory session language store for multi-turn conversations
        self._session_languages: OrderedDict = OrderedDict()
        self._max_sessions = 2000
        self._lock = Lock()

    @property
    def is_configured(self) -> bool:
        """Checks if live Bhashini API credentials are present (either Udyat key pair or direct Inference key)."""
        return bool((self.user_id and self.api_key) or self.inference_api_key)

    @property
    def is_sarvam_configured(self) -> bool:
        """Checks if live Sarvam API credentials are present."""
        return bool(self.sarvam_service and self.sarvam_service.is_configured)

    def set_session_language(self, session_id: str, language: str) -> None:
        """Stores the language preference for a multi-turn conversation session."""
        if session_id and language:
            with self._lock:
                self._session_languages[session_id] = language
                self._session_languages.move_to_end(session_id)
                while len(self._session_languages) > self._max_sessions:
                    self._session_languages.popitem(last=False)

    def get_session_language(self, session_id: str) -> Optional[str]:
        """Retrieves stored language preference for a session."""
        with self._lock:
            return self._session_languages.get(session_id)

    def identify_language(
        self,
        text: str,
        session_id: Optional[str] = None,
    ) -> LanguageIdentificationResult:
        """
        Identifies the language and script of the input text using a strict layered approach:
        
        Priority:
        1. Native script and Romanized Indic text analysis
        2. Plain Latin text defaults to English
        3. Sarvam identification for unresolved text
        4. Multi-turn session language context (if session_id provided)
        5. Default to 'en-IN' / 'en' (English)
        """
        if not text or not isinstance(text, str) or not text.strip():
            return LanguageIdentificationResult(
                language_code="en-IN",
                script_code="Latn",
                request_id=None,
                provider="deterministic_fallback",
                detection_status="FALLBACK_DETECTED",
                short_code="en",
                language_name="English",
            )

        cleaned_text = text.strip()

        # 2. Fast Deterministic Unicode Script Character Frequency Analyzer
        script_counts = {
            "gu": len(re.findall(r"[\u0A80-\u0AFF]", cleaned_text)),  # Gujarati
            "devanagari": len(re.findall(r"[\u0900-\u097F]", cleaned_text)),  # Hindi / Marathi
            "ta": len(re.findall(r"[\u0B80-\u0BFF]", cleaned_text)),  # Tamil
            "te": len(re.findall(r"[\u0C00-\u0C7F]", cleaned_text)),  # Telugu
            "kn": len(re.findall(r"[\u0C80-\u0CFF]", cleaned_text)),  # Kannada
            "ml": len(re.findall(r"[\u0D00-\u0D7F]", cleaned_text)),  # Malayalam
            "bn": len(re.findall(r"[\u0980-\u09FF]", cleaned_text)),  # Bengali / Assamese
            "or": len(re.findall(r"[\u0B00-\u0B7F]", cleaned_text)),  # Odia
            "pa": len(re.findall(r"[\u0A00-\u0A7F]", cleaned_text)),  # Punjabi
            "ur": len(re.findall(r"[\u0600-\u06FF]", cleaned_text)),  # Urdu
        }

        max_script, count = max(script_counts.items(), key=lambda x: x[1])
        if count > 0:
            if max_script == "devanagari":
                # Distinguish Marathi from Hindi using common grammatical markers
                marathi_markers = ["आहे", "काय", "कसा", "मासे", "मासेमारी", "नाही", "होते", "करावे", "आहेत", "कुठे", "सांगा"]
                if any(m in cleaned_text for m in marathi_markers):
                    detected = "mr"
                else:
                    detected = "hi"
                script_code = "Deva"
            else:
                detected = max_script
                script_map = {
                    "gu": "Gujr",
                    "ta": "Taml",
                    "te": "Telu",
                    "kn": "Knda",
                    "ml": "Mlym",
                    "bn": "Beng",
                    "or": "Orya",
                    "pa": "Guru",
                    "ur": "Arab",
                }
                script_code = script_map.get(detected, "Deva")

            if session_id:
                self.set_session_language(session_id, detected)

            full_code = SHORT_CODE_TO_SARVAM.get(detected, f"{detected}-IN")
            lang_name = SUPPORTED_LANGUAGES.get(detected, "Unknown")

            return LanguageIdentificationResult(
                language_code=full_code,
                script_code=script_code,
                request_id=None,
                provider="deterministic_fallback",
                detection_status="FALLBACK_DETECTED",
                short_code=detected,
                language_name=lang_name,
            )

        # 3. Romanized Indic & Code-Mixing Detection (Latin script input for Indian languages)
        romanized_res = detect_romanized_indic(cleaned_text)
        if romanized_res:
            rom_lang, rom_script, rom_name = romanized_res
            if session_id:
                self.set_session_language(session_id, rom_lang)
            full_code = SHORT_CODE_TO_SARVAM.get(rom_lang, f"{rom_lang}-IN")
            return LanguageIdentificationResult(
                language_code=full_code,
                script_code=rom_script,
                request_id=None,
                provider="romanized_indic_detector",
                detection_status="ROMANIZED_DETECTED",
                short_code=rom_lang,
                language_name=rom_name,
            )

        # Native script and Romanized Indic markers take precedence over remote
        # guesses. Plain Latin input must not become Telugu because text-lid
        # misclassifies a short English phrase (e.g. "Emergency numbers").
        if re.search(r"[a-zA-Z]", cleaned_text) and all(ord(c) < 128 for c in cleaned_text):
            if session_id:
                self.set_session_language(session_id, "en")
            return LanguageIdentificationResult(
                language_code="en-IN", script_code="Latn", request_id=None,
                provider="local_text_analysis", detection_status="LOCAL_DETECTED",
                short_code="en", language_name="English",
            )

        # Only unresolved text needs an external identification request.
        if any(c.isalpha() for c in cleaned_text) and self.sarvam_service and self.is_sarvam_configured:
            sarvam_res = self.sarvam_service.identify_language(cleaned_text)
            if sarvam_res is not None:
                if session_id:
                    self.set_session_language(session_id, sarvam_res.short_code)
                return sarvam_res

        # 4. Session Language Store (for Latin/ASCII queries in existing regional sessions)
        session_lang = self.get_session_language(session_id) if session_id else None
        if session_lang:
            full_code = SHORT_CODE_TO_SARVAM.get(session_lang, f"{session_lang}-IN")
            return LanguageIdentificationResult(
                language_code=full_code,
                script_code="Latn",
                request_id=None,
                provider="session_cache",
                detection_status="FALLBACK_DETECTED",
                short_code=session_lang,
                language_name=SUPPORTED_LANGUAGES.get(session_lang, "English"),
            )

        # 5. Default to English (en-IN / en)
        return LanguageIdentificationResult(
            language_code="en-IN",
            script_code="Latn",
            request_id=None,
            provider="deterministic_fallback",
            detection_status="FALLBACK_DETECTED",
            short_code="en",
            language_name="English",
        )

    def detect_language(self, text: str, session_id: Optional[str] = None) -> str:
        """
        Detects the Indian regional language code of the text (2-letter ISO 639-1 code).
        Maintains backward compatibility with all Matsya components and tests.
        """
        return self.identify_language(text, session_id=session_id).short_code

    def determine_query_language(
        self,
        text: str,
        requested_lang: Optional[str] = None,
        session_id: Optional[str] = None,
        user_profile_lang: Optional[str] = None,
        transcription_provider: str = "typed",
    ) -> QueryLanguageDecision:
        """
        Multilingual Policy & Code-Switching Determination:
        1. Explicit instruction ("Answer in Gujarati", "हिंदी में बताओ")
        2. Saved profile preference
        3. Substantive question language (strip greetings like "Hi, how are you?", "Kem cho")
        4. Mixed sentences: prefer language of LATEST substantive sentence
        5. Code-switching support (e.g. Indic script with English technical loanwords)
        6. Multi-turn session language
        7. English fallback
        """
        if not text or not isinstance(text, str) or not text.strip():
            return QueryLanguageDecision(
                original_transcript=text or "",
                detected_languages=["en"],
                dominant_language="en",
                response_language="en",
                english_normalized_query="",
                language_confidence=1.0,
                transcription_provider=transcription_provider,
                fallback_used=False,
            )

        cleaned_text = text.strip()

        # 1. Priority 1: Explicit user instruction in query
        explicit_lang = find_explicit_instruction(cleaned_text)
        if explicit_lang and explicit_lang in SUPPORTED_LANGUAGES:
            if session_id:
                self.set_session_language(session_id, explicit_lang)
            stripped_instr = EXPLICIT_INSTRUCTION_REGEX.sub("", cleaned_text)
            for pat, _ in INDIC_EXPLICIT_PATTERNS:
                stripped_instr = pat.sub("", stripped_instr)
            body_lid = self.identify_language(stripped_instr.strip() or cleaned_text, session_id=None)
            input_is_english = (body_lid.short_code == "en")
            eng_norm = (
                cleaned_text
                if explicit_lang == "en" or input_is_english
                else self.translate(cleaned_text, source_lang=body_lid.short_code or explicit_lang, target_lang="en")
            )
            return QueryLanguageDecision(
                original_transcript=cleaned_text,
                detected_languages=[explicit_lang],
                dominant_language=explicit_lang,
                response_language=explicit_lang,
                english_normalized_query=eng_norm,
                language_confidence=1.0,
                transcription_provider=transcription_provider,
                fallback_used=False,
            )

        # 2. Sentence/Segment-Aware Determination (preserve decimal coordinates like 18.92)
        raw_segments = [s.strip() for s in re.split(r'(?:[\n\r!?।]+|(?<!\d)\.(?!\d))', cleaned_text) if s.strip()]
        if not raw_segments:
            raw_segments = [cleaned_text]

        substantive_segments: List[Tuple[str, str]] = []
        greeting_segments: List[Tuple[str, str]] = []
        detected_languages: List[str] = []

        for seg in raw_segments:
            lid_result = self.identify_language(seg, session_id=None)
            seg_lang = lid_result.short_code
            if is_greeting_segment(seg):
                greeting_segments.append((seg, seg_lang))
            else:
                substantive_segments.append((seg, seg_lang))
                if seg_lang not in detected_languages:
                    detected_languages.append(seg_lang)

        chosen_lang = "en"
        dominant_lang = "en"
        confidence = 0.9

        fallback_used = False
        if substantive_segments:
            # Rule: For mixed sentences, prefer language of LATEST substantive sentence
            latest_seg, latest_lang = substantive_segments[-1]
            chosen_lang = latest_lang
            dominant_lang = latest_lang
            confidence = 0.95
        elif greeting_segments:
            # Regional greeting present without substantive segments (e.g. "Kem cho?", "Namaste")
            for _, g_lang in greeting_segments:
                if g_lang != "en":
                    chosen_lang = g_lang
                    dominant_lang = g_lang
                    if g_lang not in detected_languages:
                        detected_languages.append(g_lang)
                    break
            if chosen_lang == "en":
                chosen_lang = greeting_segments[-1][1]
                dominant_lang = chosen_lang

        # Fallback hierarchy if substantive query is in English / Latin script without non-English markers:
        # Check: Saved profile preference -> requested_lang -> session language -> English
        emergency_number_markers = (
            "emergency number",
            "emergency numbers",
            "emergency contact",
            "emergency contacts",
            "emergency helpline",
            "coast guard number",
        )
        preserve_english_for_emergency_lookup = any(marker in cleaned_text.lower() for marker in emergency_number_markers)

        if chosen_lang == "en" and not any(l != "en" for l in detected_languages) and not preserve_english_for_emergency_lookup:
            norm_profile = (user_profile_lang or "").lower().split("-")[0]
            norm_requested = (requested_lang or "").lower().split("-")[0]
            session_lang = self.get_session_language(session_id) if session_id else None

            # Priority 3: Saved profile preference
            if norm_profile and norm_profile in SUPPORTED_LANGUAGES and norm_profile not in ("en", "auto"):
                chosen_lang = norm_profile
                dominant_lang = norm_profile
                fallback_used = True
                confidence = 0.8
            elif transcription_provider != "typed" and norm_requested and norm_requested in SUPPORTED_LANGUAGES and norm_requested not in ("en", "auto"):
                chosen_lang = norm_requested
                dominant_lang = norm_requested
                fallback_used = True
                confidence = 0.8
            # Priority 6: Multi-turn session language
            elif session_lang and session_lang in SUPPORTED_LANGUAGES and session_lang != "en":
                chosen_lang = session_lang
                dominant_lang = session_lang
                fallback_used = True
                confidence = 0.75

        if session_id and chosen_lang in SUPPORTED_LANGUAGES:
            self.set_session_language(session_id, chosen_lang)

        # Normalize query to English only if the input actually contains non-English text
        input_has_non_english = any(l != "en" for l in detected_languages) or (not substantive_segments and chosen_lang != "en" and bool(greeting_segments))
        if chosen_lang != "en" and input_has_non_english:
            english_normalized = self.translate(cleaned_text, source_lang=dominant_lang, target_lang="en")
        else:
            english_normalized = cleaned_text

        if not detected_languages:
            detected_languages = [chosen_lang]

        return QueryLanguageDecision(
            original_transcript=cleaned_text,
            detected_languages=detected_languages,
            dominant_language=dominant_lang,
            response_language=chosen_lang,
            english_normalized_query=english_normalized,
            language_confidence=confidence,
            transcription_provider=transcription_provider,
            fallback_used=fallback_used,
        )

    def _get_pipeline_config(self, source_lang: str, target_lang: str) -> Optional[Dict[str, Any]]:
        """
        Retrieves and caches pipeline configuration from MeitY Bhashini API.
        """
        cache_key = (source_lang, target_lang)
        with self._lock:
            cached = self._pipeline_cache.get(cache_key)
            if cached and (monotonic() - cached[0]) < self._pipeline_cache_ttl:
                self._pipeline_cache.move_to_end(cache_key)
                return cached[1]
            if cached:
                del self._pipeline_cache[cache_key]

        if not self.is_configured:
            return None

        if self.user_id and self.api_key:
            headers = {
                "userID": self.user_id,
                "ulcaApiKey": self.api_key,
                "Content-Type": "application/json",
            }

            payload = {
                "pipelineTasks": [
                    {
                        "taskType": "translation",
                        "config": {
                            "language": {
                                "sourceLanguage": source_lang,
                                "targetLanguage": target_lang,
                            }
                        },
                    }
                ],
                "pipelineRequestConfig": {
                    "pipelineId": self.pipeline_id,
                },
            }

            try:
                with httpx.Client(timeout=8.0) as client:
                    response = client.post(self.pipeline_config_url, headers=headers, json=payload)
                    if response.status_code == 200:
                        data = response.json()

                        # Extract callback URL and inference API keys
                        callback_url = data.get("pipelineInferenceAPIEndPoint", {}).get("callbackUrl")
                        inference_auth = data.get("pipelineInferenceAPIEndPoint", {}).get("inferenceApiKey", {})
                        auth_name = inference_auth.get("name", "Authorization")
                        auth_value = inference_auth.get("value") or self.inference_api_key or self.api_key

                        # Extract service ID
                        service_id = None
                        tasks = data.get("pipelineResponseConfig", [])
                        if tasks and "config" in tasks[0] and tasks[0]["config"]:
                            service_id = tasks[0]["config"][0].get("serviceId")

                        if callback_url and service_id:
                            config_data = {
                                "callback_url": callback_url,
                                "service_id": service_id,
                                "auth_name": auth_name,
                                "auth_value": auth_value,
                            }
                            with self._lock:
                                self._pipeline_cache[cache_key] = (monotonic(), config_data)
                                self._pipeline_cache.move_to_end(cache_key)
                                while len(self._pipeline_cache) > self._pipeline_cache_max:
                                    self._pipeline_cache.popitem(last=False)
                            return config_data
            except Exception as err:
                logger.warning(f"Bhashini pipeline config call failed: {type(err).__name__}")

        # Fallback to direct Dhruva pipeline inference endpoint when inference key is present
        if self.inference_api_key:
            default_service_id = BHASHINI_MODELS["translation"].get("default", "ai4bharat/indictrans-v2-all-gpu--t4")
            config_data = {
                "callback_url": "https://dhruva-api.bhashini.gov.in/services/inference/pipeline",
                "service_id": default_service_id,
                "auth_name": "Authorization",
                "auth_value": self.inference_api_key,
            }
            with self._lock:
                self._pipeline_cache[cache_key] = (monotonic(), config_data)
                self._pipeline_cache.move_to_end(cache_key)
                while len(self._pipeline_cache) > self._pipeline_cache_max:
                    self._pipeline_cache.popitem(last=False)
            return config_data

        return None

    def _call_bhashini_compute(
        self,
        text: str,
        source_lang: str,
        target_lang: str,
        config: Dict[str, Any],
    ) -> Optional[str]:
        """Executes compute request against Bhashini inference endpoint."""
        from app.services.provider_health import record

        callback_url = config["callback_url"]
        service_id = config["service_id"]
        auth_name = config.get("auth_name", "Authorization")
        auth_value = config.get("auth_value", "")

        headers = {
            auth_name: auth_value,
            "Content-Type": "application/json",
        }

        payload = {
            "pipelineTasks": [
                {
                    "taskType": "translation",
                    "config": {
                        "language": {
                            "sourceLanguage": source_lang,
                            "targetLanguage": target_lang,
                        },
                        "serviceId": service_id,
                    },
                }
            ],
            "inputData": {
                "input": [{"source": text}]
            },
        }

        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.post(callback_url, headers=headers, json=payload)
                if response.status_code == 200:
                    data = response.json()
                    pipeline_res = data.get("pipelineResponse", [])
                    if pipeline_res and "output" in pipeline_res[0]:
                        outputs = pipeline_res[0]["output"]
                        if outputs and isinstance(outputs[0], dict) and outputs[0].get("target"):
                            record("bhashini_translation", success=True, http_status=200)
                            return outputs[0]["target"]
                record("bhashini_translation", success=False, http_status=response.status_code, reason="UPSTREAM_HTTP_ERROR")
        except Exception as err:
            record("bhashini_translation", success=False, reason=type(err).__name__)
            logger.warning(f"Bhashini compute call failed: {type(err).__name__}")

        return None

    def _translate_with_gemini(self, text: str, source_lang: str, target_lang: str) -> Optional[str]:
        """High quality GenAI fallback translation when live Bhashini credentials are absent."""
        gemini_key = os.getenv("GEMINI_API_KEY")
        if not gemini_key:
            return None

        source_name = SUPPORTED_LANGUAGES.get(source_lang, source_lang)
        target_name = SUPPORTED_LANGUAGES.get(target_lang, target_lang)

        prompt = (
            f"You are a professional maritime translator for Indian languages. "
            f"Translate the following text accurately from {source_name} to {target_name}. "
            f"Preserve all coordinates, numerical values, markdown formatting, emojis, and safety terms exactly. "
            f"Respond ONLY with the translated text without commentary or conversational prefixes.\n\n"
            f"Text to translate:\n{text}"
        )

        try:
            try:
                from google import genai
                client = genai.Client(api_key=gemini_key.strip(), http_options={"timeout": 15000})
                for model_name in ["gemini-3.7-flash", "gemini-3.5-flash", "gemini-3.6-flash", "gemini-flash-latest"]:
                    try:
                        response = client.models.generate_content(
                            model=model_name,
                            contents=prompt,
                            config={"automatic_function_calling": {"disable": True}},
                        )
                        translated = response.text.strip()
                        if translated:
                            return translated
                    except Exception:
                        continue
            except (ImportError, AttributeError):
                try:
                    import google.generativeai as gai
                    gai.configure(api_key=gemini_key.strip())
                    for model_name in ["gemini-3.6-flash", "gemini-flash-latest", "gemini-3.7-flash"]:
                        try:
                            model = gai.GenerativeModel(model_name)
                            response = model.generate_content(prompt)
                            translated = response.text.strip()
                            if translated:
                                return translated
                        except Exception:
                            continue
                except Exception as gai_err:
                    logger.warning(f"GenerativeAI SDK fallback translation failed: {gai_err}")
        except Exception as err:
            logger.warning(f"Gemini fallback translation failed: {err}")

        return None

    def _translate_with_dictionary(self, text: str, source_lang: str, target_lang: str) -> str:
        """Quarantined: keyword rewrites are not verified translations."""
        return text
        if target_lang == "en":
            q = text.lower().strip()

            # 1. Safety tomorrow / future sailing / fishing clearance
            tomorrow_words = ["કાલે", "આવતીકાલે", "આવતીકાલ", "કલ", "कल", "उद्या", "நாளை", "రేపు", "നാളെ", "কাল", "kale", "kal", "udya", "naalai", "repu", "naale", "tomorrow", "subah", "savaar", "morning"]
            action_words = ["સુરક્ષિત", "સલામત", "જાઉં", "જવું", "જવાય", "જઈ", "માછીમારી", "सुरक्षित", "जाना", "जा", "सकता", "मछली", "पकड़ने", "safe", "fishing", "machli", "machhimari", "karva", "karvu", "shaku", "shakay", "weather", "kaisa", "kevu"]
            if any(k in q for k in tomorrow_words) and any(s in q for s in action_words):
                return "Is it safe to venture into the sea tomorrow morning?"

            # 2. Wind speed, direction & breeze
            if any(k in q for k in [
                "પવન", "હવા", "વારા", "காற்று", "గాలి", "കാറ്റ്", "বাতাস", "pavan", "hawa",
                "vara", "kaatru", "gaali", "kaattu", "wind speed", "wind direction", "breeze", "wind"
            ]):
                return "What is the wind speed, wave height, and marine weather condition near my location?"

            # 3. Wave height & swell period
            if any(k in q for k in [
                "મોજાં", "મોજા", "મોજુ", "તરંગ", "लहरें", "लहर", "लाटा", "लाट", "அலை", "అలలు",
                "തിരമാല", "ঢেউ", "moja", "moju", "leher", "leherein", "lata", "alai", "alalu", "wave height", "swell", "wave", "waves"
            ]):
                return "What is the wave height and swell condition near my location?"

            # 4. Sea Surface Temperature (SST) & Thermal Fronts
            if any(k in q for k in [
                "sst", "sea surface temperature", "sea temperature", "water temperature", "thermal front",
                "તાપમાન", "तापमान", "குளோரோபில்", "chlorophyll", "chlorophyll-a"
            ]):
                return "What is the Sea Surface Temperature (SST) and chlorophyll concentration near my location?"

            # 5. Distance to Coast / Maritime Boundary / EEZ
            if any(k in q for k in [
                "સરહદ", "સીમા", "તટ", "સીમારેખા", "सीमा", "तट", "எல்லை", "తీరం", "border", "boundary",
                "imbl", "eez", "coast", "territorial", "sarhad", "seema", "kinaro", "tat", "how far", "distance to"
            ]):
                return "How far am I from the EEZ boundary and am I inside Indian territorial waters?"

            # 6. Tide timings & forecast
            if any(k in q for k in [
                "ભરતી", "ઓટ", "જ્વાર", "ज्वार", "भाटा", "भरती", "ओहोटी", "வேலியேற்றம்", "వరద",
                "വേലിയേറ്റം", "জোয়ার", "ভাটা", "bharti", "jwar", "tide", "high tide", "low tide"
            ]):
                return "What are the tide, weather, and sea conditions near my fishing location?"

            # 7. Proactive Hazard, Lightning & Cyclone Alerts
            if any(k in q for k in [
                "વાવાઝોડું", "વીજળી", "તોફાન", "तूफान", "बिजली", "चक्रवात", "वादळ", "புயல்", "மின்னல்",
                "తుఫాను", "മിന്നൽ", "ঝড়", "vavazodu", "vijli", "toofan", "bijli", "cyclone", "wadal", "alert", "warning"
            ]):
                return "Are there any lightning or cyclone alerts in my area?"

            # 8. Safest Navigational Route
            if any(k in q for k in [
                "રસ્તો", "માર્ગ", "मार्ग", "दिशा", "வழித்தடம்", "route", "rasto", "marga", "safest route",
                "navigation path", "corridor"
            ]):
                return "What is the safest route for a fishing vessel considering weather and sea-state conditions?"

            # 9. Fish Productivity Decline Ecological Analysis
            if any(k in q for k in [
                "ઘટાડો", "કમી", "ગિરાવટ", "घट", "गिरावट", "कम", "குறைவு", "decline", "ghatado", "kami",
                "ghat", "productivity decline", "fish declined"
            ]):
                return "Why has fish productivity declined in a particular coastal region?"

            # 10. Zones to Avoid & Geofencing Avoidance
            if any(k in q for k in [
                "ટાળવા", "બચવું", "જોખમી ઝોન", "बचना", "निषिद्ध", "खतरनाक", "தவிர்க்க", "avoid",
                "avoided", "prohibited zone", "talva", "bachna", "zones to avoid"
            ]):
                return "Which fishing zones should be avoided due to hazardous marine conditions or geofencing restrictions?"

            # 11. Emergency Breakdown / Distress / SOS
            if any(k in q for k in [
                "એન્જિન", "ખરાબ", "મદદ", "ડૂબી", "ઇમરજન્સી", "इंजन", "खराब", "मदद", "डूब", "आपातकालीन",
                "engine", "kharab", "madad", "help", "sos", "mayday", "pan-pan", "emergency", "breakdown"
            ]):
                return "Emergency: Boat engine failure at sea, need immediate distress guidance."

            # 12. Government Schemes & Subsidies
            if any(k in q for k in [
                "યોજના", "સહાય", "સબસિડી", "योजना", "सब्सिडी", "திட்டம்", "scheme", "yojana", "sahay",
                "subsidy", "pmmsy", "kcc"
            ]):
                return "Which government schemes and fisheries subsidies are available for coastal fishermen?"

            # 13. Nearest Potential Fishing Zone (PFZ)
            if any(k in q for k in [
                "પીએફઝેડ", "મત્સ્ય", "માછીમારી", "ઝોન", "મછલી", "मछली", "मत्स्य", "मासेमारी", "மீன்பிடி",
                "చేపల", "മത്സ്യബന്ധന", "মাছ", "pfz", "machhli", "machhimari", "masemari", "meen",
                "fishing zone", "catch fish", "nearest", "kya che", "kahan hai", "closest"
            ]):
                return "Where is the nearest Potential Fishing Zone (PFZ) today?"

            # 14. General Safety Clearance
            if any(k in q for k in [
                "સુરક્ષિત", "સલામત", "સલામતી", "જવાય", "જવું", "सुरक्षित", "सुरक्षा", "जाना", "जाऊं",
                "safe", "safety", "surakshit", "salamat", "sailing", "go to sea"
            ]):
                return "Is it safe to go to sea for fishing near my location today?"

            return text

        # English to Target Language translation
        translations = MARITIME_TRANSLATIONS.get(target_lang, {})
        translated_text = text
        for eng, regional in translations.items():
            translated_text = translated_text.replace(eng, regional)

        return translated_text

    def translate_bhashini(
        self,
        text: str,
        source_lang: str,
        target_lang: str,
        service_id: Optional[str] = None,
    ) -> Optional[str]:
        """
        Translates text directly using Bhashini NMT (MeitY ULCA / Dhruva).
        Bypasses other providers, returning translated string or None on failure.
        """
        if not text or not text.strip() or source_lang == target_lang:
            return text
        if not self.is_configured:
            return None

        config = self._get_pipeline_config(source_lang, target_lang)
        if config:
            if service_id:
                # Custom override service ID if specified by caller
                config = dict(config)
                config["service_id"] = service_id
            return self._call_bhashini_compute(text, source_lang, target_lang, config)
        return None

    def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        """
        Translates text from source_lang to target_lang.
        
        Pipeline:
        1. Identity check (source == target)
        2. Live Bhashini NMT (MeitY ULCA / Dhruva API)
        3. Gemini NMT Fallback
        4. Maritime Rule-based Domain Fallback
        """
        if not text or not text.strip() or source_lang == target_lang:
            return text

        # 1. Try Live Bhashini NMT API if credentials are present
        if self.is_configured:
            bhashini_res = self.translate_bhashini(text, source_lang, target_lang)
            if bhashini_res:
                return bhashini_res

        # 2. Try Gemini NMT Fallback
        gemini_result = self._translate_with_gemini(text, source_lang, target_lang)
        if gemini_result:
            return gemini_result

        # 3. Fallback to Maritime domain translation
        dict_result = self._translate_with_dictionary(text, source_lang, target_lang)
        if dict_result and dict_result != text:
            return dict_result

        from app.services.provider_health import ProviderUnavailable
        raise ProviderUnavailable("TRANSLATION_UNAVAILABLE")


# Singleton instance for backend application
bhashini_service = BhashiniService()
