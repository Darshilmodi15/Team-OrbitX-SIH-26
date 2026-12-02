"""Branded, localized Matsya user emails (H2 & H4) routed exclusively through the durable outbox."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
import html
import os
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy.orm import Session

from app.core.brand import APP_NAME, POWERED_BY, get_support_email
from app.db.models import DeviceSession
from app.services.notifications.outbox import EmailCategory, enqueue_email
from app.services.temporal import IST

DEFAULT_PUBLIC_BASE_URL = "https://matsya.app"

LOCALIZED_APP_NAMES: dict[str, str] = {
    "en": "Matsya",
    "hi": "मत्स्य",
    "gu": "મત્સ્ય",
    "mr": "मत्स्य",
    "ta": "மத்ஸ்யா",
    "te": "మత్స్య",
    "ml": "മത്സ്യ",
    "bn": "মৎস্য",
    "kn": "ಮತ್ಸ್ಯ",
    "or": "ମତ୍ସ୍ୟ",
    "pa": "ਮਤਸਿਆ",
}

# Concise, clear localized templates across all 11 supported languages.
_EMAIL_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "hello": "Hi {name},",
        "footer_help": "Need help? Write to {support}.",
        "footer_prefs": "Manage optional product email preferences: {prefs_url}",
        "otp_subject": "Matsya email verification code",
        "otp_heading": "Verify your email address",
        "otp_body": "Enter this 6-digit code within {mins} minutes to verify your Matsya account. If you did not sign up, you can ignore this email.",
        "welcome_subject": "Welcome to Matsya",
        "welcome_heading": "Welcome aboard, {name}",
        "welcome_body": "Your Matsya email is verified. You can now check coastal sea safety, maps, alerts, and ask Sagar Mitra in your own language.",
        "welcome_cta": "Open Matsya",
        "signin_subject": "New sign-in to your Matsya account",
        "signin_heading": "New sign-in detected",
        "signin_body": "We noticed a sign-in from a new browser, device, or location.",
        "signin_time": "Time (IST)",
        "signin_place": "Approximate place",
        "signin_browser": "Browser",
        "signin_os": "System",
        "signin_not_you": "Not you? Reset your password",
        "pwd_subject": "Your Matsya password was changed",
        "pwd_heading": "Password updated",
        "pwd_body": "Your Matsya account password was changed on {time_ist}. All previous sessions were signed out. If you did not make this change, reset your password immediately or contact {support}.",
        "loc_subject": "Matsya location sharing receipt",
        "loc_heading": "Location shared",
        "loc_body": "Your location was shared on Matsya. Keep this receipt for your records.",
        "loc_coords": "Coordinates",
        "loc_accuracy": "GPS accuracy",
        "loc_time": "Time (IST)",
        "loc_maps": "Open in Google Maps",
        "sos_subject": "URGENT: Matsya SOS recorded ({sos_id})",
        "sos_heading": "SOS distress record saved",
        "sos_body": "Your SOS request ({sos_id}) has been recorded for authorized coastal officers. Matsya does NOT dispatch rescue itself — in an emergency, call 112 or the Indian Coast Guard on 1554 immediately.",
        "sos_call_reminder": "Call 112 or Indian Coast Guard 1554 immediately (or VHF Channel 16).",
        "fb_subject": "Thanks for your feedback on Matsya",
        "fb_heading": "We received your feedback",
        "fb_body": "Thank you for rating Matsya ({rating}/5) and sharing your thoughts. Our team reads every submission.",
        "export_subject": "Matsya data export confirmation",
        "export_heading": "Data export generated",
        "export_body": "A copy of your Matsya account data was exported on {time_ist} under India's DPDP Act, 2023. If you did not request this, contact {support}.",
        "delete_subject": "Your Matsya account has been deleted",
        "delete_heading": "Account deleted",
        "delete_body": "Your Matsya account was deactivated and all active sessions were revoked on {time_ist}. If you have questions or need assistance, contact {support}.",
        "misuse_subject": "Important notice about your Matsya chat usage",
        "misuse_heading": "Please keep Matsya safe and respectful",
        "misuse_body": "Several recent messages in Matsya chat were flagged under our safety and acceptable-use guidelines ({count} in the last 24 hours). Matsya is built for coastal and marine safety assistance. Repeated misuse can lead to account suspension.",
        "misuse_terms": "Read Matsya Terms of Service",
        "misuse_appeal": "If you think this was a mistake, you can appeal anytime by writing to {support}.",
    },
    "hi": {
        "hello": "नमस्ते {name},",
        "footer_help": "सहायता के लिए {support} पर लिखें।",
        "footer_prefs": "वैकल्पिक ईमेल प्राथमिकताएँ प्रबंधित करें: {prefs_url}",
        "otp_subject": "मत्स्य ईमेल सत्यापन कोड",
        "otp_heading": "अपना ईमेल सत्यापित करें",
        "otp_body": "अपना मत्स्य खाता सक्रिय करने के लिए {mins} मिनट के भीतर यह 6-अंकीय कोड दर्ज करें।",
        "welcome_subject": "मत्स्य में आपका स्वागत है",
        "welcome_heading": "मत्स्य में स्वागत है, {name}",
        "welcome_body": "आपका ईमेल सत्यापित हो गया है। अब आप समुद्री सुरक्षा स्थिति, नक्शा, चेतावनियाँ देख सकते हैं और अपनी भाषा में सागर मित्र से पूछ सकते हैं।",
        "welcome_cta": "मत्स्य खोलें",
        "signin_subject": "आपके मत्स्य खाते में नया लॉगिन",
        "signin_heading": "नया लॉगिन देखा गया",
        "signin_body": "एक नए ब्राउज़र, डिवाइस या स्थान से लॉगिन किया गया है।",
        "signin_time": "समय (IST)",
        "signin_place": "अनुमानित स्थान",
        "signin_browser": "ब्राउज़र",
        "signin_os": "सिस्टम",
        "signin_not_you": "यह आप नहीं थे? अपना पासवर्ड रीसेट करें",
        "pwd_subject": "आपका मत्स्य पासवर्ड बदल दिया गया है",
        "pwd_heading": "पासवर्ड अपडेट हुआ",
        "pwd_body": "आपका मत्स्य पासवर्ड {time_ist} को बदला गया और पिछले सभी सेशन लॉगआउट हो गए। यदि यह आपने नहीं किया, तो तुरंत पासवर्ड रीसेट करें या {support} पर संपर्क करें।",
        "loc_subject": "मत्स्य स्थान साझाकरण रसीद",
        "loc_heading": "स्थान साझा किया गया",
        "loc_body": "मत्स्य पर आपका स्थान साझा किया गया। यह रसीद अपने रिकॉर्ड के लिए रखें।",
        "loc_coords": "निर्देशांक",
        "loc_accuracy": "GPS सटीकता",
        "loc_time": "समय (IST)",
        "loc_maps": "Google Maps में खोलें",
        "sos_subject": "आपातकाल: मत्स्य SOS दर्ज ({sos_id})",
        "sos_heading": "SOS रिकॉर्ड सुरक्षित किया गया",
        "sos_body": "आपका SOS ({sos_id}) अधिकृत तटीय अधिकारियों के लिए दर्ज किया गया है। मत्स्य स्वयं बचाव दल नहीं भेजता — तुरंत 112 या भारतीय तटरक्षक बल 1554 पर कॉल करें।",
        "sos_call_reminder": "आपातकाल में तुरंत 112 या तटरक्षक बल 1554 पर कॉल करें।",
        "fb_subject": "मत्स्य पर आपके फ़ीडबैक के लिए धन्यवाद",
        "fb_heading": "आपका फ़ीडबैक प्राप्त हुआ",
        "fb_body": "मत्स्य को {rating}/5 रेटिंग देने और अपने विचार साझा करने के लिए धन्यवाद।",
        "export_subject": "मत्स्य डेटा निर्यात पुष्टि",
        "export_heading": "डेटा निर्यात तैयार",
        "export_body": "{time_ist} को आपके मत्स्य खाते के डेटा की प्रति निर्यात की गई। यदि आपने यह अनुरोध नहीं किया, तो {support} पर लिखें।",
        "delete_subject": "आपका मत्स्य खाता हटा दिया गया है",
        "delete_heading": "खाता हटाया गया",
        "delete_body": "आपका मत्स्य खाता {time_ist} को बंद कर दिया गया और सभी सक्रिय सेशन समाप्त कर दिए गए। सहायता के लिए {support} पर लिखें।",
        "misuse_subject": "मत्स्य चैट उपयोग के बारे में महत्वपूर्ण सूचना",
        "misuse_heading": "कृपया मत्स्य को सुरक्षित और सम्मानजनक रखें",
        "misuse_body": "पिछले 24 घंटों में आपके {count} चैट संदेश हमारे सुरक्षा नियमों के तहत चिह्नित किए गए। बार-बार दुरुपयोग से खाता निलंबित हो सकता है।",
        "misuse_terms": "मत्स्य की सेवा की शर्तें पढ़ें",
        "misuse_appeal": "यदि आपको लगता है कि यह गलती से हुआ, तो {support} पर अपील करें।",
    },
    "gu": {
        "hello": "નમસ્તે {name},",
        "footer_help": "મદદ માટે {support} પર લખો.",
        "footer_prefs": "વૈકલ્પિક ઇમેઇલ પસંદગીઓ: {prefs_url}",
        "otp_subject": "મત્સ્ય ઇમેઇલ ચકાસણી કોડ",
        "otp_heading": "તમારો ઇમેઇલ ચકાસો",
        "otp_body": "તમારું મત્સ્ય ખાતું સક્રિય કરવા {mins} મિનિટમાં આ 6-અંકનો કોડ દાખલ કરો.",
        "welcome_subject": "મત્સ્યમાં તમારું સ્વાગત છે",
        "welcome_heading": "મત્સ્યમાં સ્વાગત છે, {name}",
        "welcome_body": "તમારો ઇમેઇલ ચકાસાઈ ગયો છે. હવે તમે દરિયાઈ સલામતી, નકશો, ચેતવણીઓ જોઈ શકો છો અને નાખુદાને પૂછી શકો છો.",
        "welcome_cta": "મત્સ્ય ખોલો",
        "signin_subject": "તમારા મત્સ્ય ખાતામાં નવું લોગિન",
        "signin_heading": "નવું લોગિન જોવા મળ્યું",
        "signin_body": "નવા બ્રાઉઝર, ડિવાઇસ અથવા સ્થળ પરથી લોગિન થયું છે.",
        "signin_time": "સમય (IST)",
        "signin_place": "અંદાજિત સ્થળ",
        "signin_browser": "બ્રાઉઝર",
        "signin_os": "સિસ્ટમ",
        "signin_not_you": "આ તમે નથી? તમારો પાસવર્ડ રીસેટ કરો",
        "pwd_subject": "તમારો મત્સ્ય પાસવર્ડ બદલાઈ ગયો છે",
        "pwd_heading": "પાસવર્ડ અપડેટ થયો",
        "pwd_body": "તમારો મત્સ્ય પાસવર્ડ {time_ist} ના રોજ બદલાયો અને અગાઉના બધા સેશન બંધ કરાયા. જો આ તમે ન કર્યું હોય તો {support} નો સંપર્ક કરો.",
        "loc_subject": "મત્સ્ય સ્થાન શેરિંગ રસીદ",
        "loc_heading": "સ્થાન શેર થયું",
        "loc_body": "મત્સ્ય પર તમારું સ્થાન શેર કરવામાં આવ્યું છે.",
        "loc_coords": "કોઓર્ડિનેટ્સ",
        "loc_accuracy": "GPS ચોકસાઈ",
        "loc_time": "સમય (IST)",
        "loc_maps": "Google Maps માં ખોલો",
        "sos_subject": "તાત્કાલિક: મત્સ્ય SOS નોંધાયો ({sos_id})",
        "sos_heading": "SOS રેકોર્ડ સાચવાયો",
        "sos_body": "તમારો SOS ({sos_id}) અધિકૃત તટીય અધિકારીઓ માટે નોંધાયો છે. મત્સ્ય પોતે બચાવ મોકલતું નથી — તરત 112 અથવા કોસ્ટ ગાર્ડ 1554 પર કૉલ કરો.",
        "sos_call_reminder": "કટોકટીમાં તરત 112 અથવા કોસ્ટ ગાર્ડ 1554 પર કૉલ કરો.",
        "fb_subject": "મત્સ્ય પર તમારા પ્રતિસાદ બદલ આભાર",
        "fb_heading": "અમને તમારો પ્રતિસાદ મળ્યો છે",
        "fb_body": "મત્સ્યને {rating}/5 રેટિંગ આપવા અને તમારા સૂચનો મોકલવા બદલ આભાર.",
        "export_subject": "મત્સ્ય ડેટા એક્સપોર્ટ પુષ્ટિ",
        "export_heading": "ડેટા એક્સપોર્ટ તૈયાર",
        "export_body": "{time_ist} ના રોજ તમારા મત્સ્ય ખાતાનો ડેટા એક્સપોર્ટ થયો. જો તમે વિનંતી ન કરી હોય તો {support} પર લખો.",
        "delete_subject": "તમારું મત્સ્ય ખાતું કાઢી નાખવામાં આવ્યું છે",
        "delete_heading": "ખાતું કાઢી નાખ્યું",
        "delete_body": "તમારું મત્સ્ય ખાતું {time_ist} ના રોજ બંધ કરવામાં આવ્યું છે. કોઈપણ પ્રશ્ન માટે {support} પર સંપર્ક કરો.",
        "misuse_subject": "મત્સ્ય ચેટ ઉપયોગ અંગે મહત્વની સૂચના",
        "misuse_heading": "કૃપા કરીને મત્સ્યને સુરક્ષિત અને સન્માનજનક રાખો",
        "misuse_body": "છેલ્લા 24 કલાકમાં તમારા {count} ચેટ સંદેશાઓ અમારા સુરક્ષા નિયમો હેઠળ ફ્લેગ થયા છે. વારંવાર દુરુપયોગથી ખાતું સસ્પેન્ડ થઈ શકે છે.",
        "misuse_terms": "મત્સ્યની શરતો વાંચો",
        "misuse_appeal": "જો આ ભૂલથી થયું હોય તો {support} પર અપીલ કરો.",
    },
    "mr": {
        "hello": "नमस्कार {name},",
        "footer_help": "मदतीसाठी {support} वर लिहा.",
        "footer_prefs": "ऐच्छिक ईमेल प्राधान्ये: {prefs_url}",
        "otp_subject": "मत्स्य ईमेल पडताळणी कोड",
        "otp_heading": "तुमचा ईमेल पडताळा",
        "otp_body": "तुमचे मत्स्य खाते सुरू करण्यासाठी {mins} मिनिटांत हा 6-अंकी कोड प्रविष्ट करा.",
        "welcome_subject": "मत्स्यमध्ये आपले स्वागत आहे",
        "welcome_heading": "मत्स्यमध्ये स्वागत, {name}",
        "welcome_body": "तुमचा ईमेल पडताळला गेला आहे. आता तुम्ही समुद्र सुरक्षा, नकाशा, इशारे पाहू शकता आणि दर्यासारंगला विचारू शकता.",
        "welcome_cta": "मत्स्य उघडा",
        "signin_subject": "तुमच्या मत्स्य खात्यात नवीन लॉगिन",
        "signin_heading": "नवीन लॉगिन आढळले",
        "signin_body": "नवीन ब्राउझर, डिव्हाइस किंवा ठिकाणाहून लॉगिन झाले आहे.",
        "signin_time": "वेळ (IST)",
        "signin_place": "अंदाजे ठिकाण",
        "signin_browser": "ब्राउझर",
        "signin_os": "सिस्टम",
        "signin_not_you": "हे तुम्ही नाही का? पासवर्ड रीसेट करा",
        "pwd_subject": "तुमचा मत्स्य पासवर्ड बदलला गेला आहे",
        "pwd_heading": "पासवर्ड अपडेट झाला",
        "pwd_body": "तुमचा मत्स्य पासवर्ड {time_ist} रोजी बदलला गेला. तुम्ही हे केले नसल्यास {support} वर संपर्क साधा.",
        "loc_subject": "मत्स्य स्थान शेअर पावती",
        "loc_heading": "स्थान शेअर केले",
        "loc_body": "मत्स्यवर तुमचे स्थान शेअर करण्यात आले आहे.",
        "loc_coords": "निर्देशांक",
        "loc_accuracy": "GPS अचूकता",
        "loc_time": "वेळ (IST)",
        "loc_maps": "Google Maps मध्ये उघडा",
        "sos_subject": "तातडीचे: मत्स्य SOS नोंदवला ({sos_id})",
        "sos_heading": "SOS नोंद जतन केली",
        "sos_body": "तुमचा SOS ({sos_id}) अधिकाऱ्यांसाठी नोंदवला गेला आहे. मत्स्य स्वतः बचाव पाठवत नाही — तात्काळ 112 किंवा तटरक्षक दल 1554 वर कॉल करा.",
        "sos_call_reminder": "आपत्कालीन स्थितीत तात्काळ 112 किंवा तटरक्षक दल 1554 वर कॉल करा.",
        "fb_subject": "मत्स्यवरील तुमच्या अभिप्रायाबद्दल धन्यवाद",
        "fb_heading": "तुमचा अभिप्राय मिळाला",
        "fb_body": "मत्स्यला {rating}/5 रेटिंग दिल्याबद्दल आणि अभिप्राय पाठवल्याबद्दल धन्यवाद.",
        "export_subject": "मत्स्य डेटा निर्यात पुष्टी",
        "export_heading": "डेटा निर्यात पूर्ण",
        "export_body": "{time_ist} रोजी तुमच्या मत्स्य खात्याचा डेटा निर्यात केला गेला. तुम्ही विनंती केली नसल्यास {support} वर लिहा.",
        "delete_subject": "तुमचे मत्स्य खाते हटवले गेले आहे",
        "delete_heading": "खाते हटवले",
        "delete_body": "तुमचे मत्स्य खाते {time_ist} रोजी बंद केले गेले. मदतीसाठी {support} वर संपर्क साधा.",
        "misuse_subject": "मत्स्य चॅट वापराबद्दल महत्त्वाची सूचना",
        "misuse_heading": "कृपया मत्स्य सुरक्षित आणि आदरयुक्त ठेवा",
        "misuse_body": "मागील 24 तासांत तुमचे {count} चॅट संदेश सुरक्षितता नियमांनुसार फ्लॅग झाले आहेत. वारंवार गैरवापरामुळे खाते निलंबित होऊ शकते.",
        "misuse_terms": "मत्स्यच्या अटी वाचा",
        "misuse_appeal": "ही चूक वाटल्यास {support} वर अपील करा.",
    },
    "ta": {
        "hello": "வணக்கம் {name},",
        "footer_help": "உதவிக்கு {support} முகவரிக்கு எழுதுங்கள்.",
        "footer_prefs": "விருப்ப மின்னஞ்சல் அமைப்புகள்: {prefs_url}",
        "otp_subject": "மத்ஸ்யா மின்னஞ்சல் சரிபார்ப்புக் குறியீடு",
        "otp_heading": "உங்கள் மின்னஞ்சலைச் சரிபார்க்கவும்",
        "otp_body": "உங்கள் மத்ஸ்யா கணக்கைச் செயல்படுத்த {mins} நிமிடங்களுக்குள் இந்த 6 இலக்கக் குறியீட்டை உள்ளிடவும்.",
        "welcome_subject": "மத்ஸ்யாவிற்கு வரவேற்கிறோம்",
        "welcome_heading": "வரவேற்கிறோம், {name}",
        "welcome_body": "உங்கள் மின்னஞ்சல் சரிபார்க்கப்பட்டது. இப்போது கடல் பாதுகாப்பு, வரைபடம், எச்சரிக்கைகளைப் பார்க்கலாம்.",
        "welcome_cta": "மத்ஸ்யாவைத் திற",
        "signin_subject": "உங்கள் மத்ஸ்யா கணக்கில் புதிய உள்நுழைவு",
        "signin_heading": "புதிய உள்நுழைவு கண்டறியப்பட்டது",
        "signin_body": "புதிய உலாவி, சாதனம் அல்லது இடத்திலிருந்து உள்நுழைவு செய்யப்பட்டுள்ளது.",
        "signin_time": "நேரம் (IST)",
        "signin_place": "தோராயமான இடம்",
        "signin_browser": "உலாவி",
        "signin_os": "அமைப்பு",
        "signin_not_you": "நீங்கள் இல்லையா? கடவுச்சொல்லை மீட்டமைக்கவும்",
        "pwd_subject": "உங்கள் மத்ஸ்யா கடவுச்சொல் மாற்றப்பட்டது",
        "pwd_heading": "கடவுச்சொல் புதுப்பிக்கப்பட்டது",
        "pwd_body": "{time_ist} அன்று உங்கள் கடவுச்சொல் மாற்றப்பட்டது. நீங்கள் செய்யவில்லை எனில் {support} ஐத் தொடர்பு கொள்ளவும்.",
        "loc_subject": "மத்ஸ்யா இருப்பிடப் பகிர்வு ரசீது",
        "loc_heading": "இருப்பிடம் பகிரப்பட்டது",
        "loc_body": "மத்ஸ்யாவில் உங்கள் இருப்பிடம் பகிரப்பட்டது.",
        "loc_coords": "ஆயத்தொலைவுகள்",
        "loc_accuracy": "GPS துல்லியம்",
        "loc_time": "நேரம் (IST)",
        "loc_maps": "Google Maps இல் திற",
        "sos_subject": "அவசரம்: மத்ஸ்யா SOS பதிவு ({sos_id})",
        "sos_heading": "SOS பதிவு சேமிக்கப்பட்டது",
        "sos_body": "உங்கள் SOS ({sos_id}) அதிகாரிகளுக்காகப் பதிவு செய்யப்பட்டது. மத்ஸ்யா மீட்பு அனுப்பாது — உடனே 112 அல்லது கடலோர காவல்படை 1554 ஐ அழைக்கவும்.",
        "sos_call_reminder": "அவசரநிலையில் உடனடியாக 112 அல்லது கடலோர காவல்படை 1554 ஐ அழைக்கவும்.",
        "fb_subject": "உங்கள் கருத்துக்கு நன்றி — மத்ஸ்யா",
        "fb_heading": "உங்கள் கருத்து கிடைத்தது",
        "fb_body": "மத்ஸ்யாவிற்கு {rating}/5 மதிப்பீடு அளித்ததற்கு நன்றி.",
        "export_subject": "மத்ஸ்யா தரவு ஏற்றுமதி உறுதிப்படுத்தல்",
        "export_heading": "தரவு ஏற்றுமதி தயார்",
        "export_body": "{time_ist} அன்று உங்கள் மத்ஸ்யா தரவு ஏற்றுமதி செய்யப்பட்டது. நீங்கள் கோரவில்லை எனில் {support} ஐத் தொடர்பு கொள்ளவும்.",
        "delete_subject": "உங்கள் மத்ஸ்யா கணக்கு நீக்கப்பட்டது",
        "delete_heading": "கணக்கு நீக்கப்பட்டது",
        "delete_body": "{time_ist} அன்று உங்கள் மத்ஸ்யா கணக்கு முடக்கப்பட்டது. உதவிக்கு {support} ஐத் தொடர்பு கொள்ளவும்.",
        "misuse_subject": "மத்ஸ்யா அரட்டை பயன்பாடு குறித்த முக்கிய அறிவிப்பு",
        "misuse_heading": "மத்ஸ்யாவைப் பாதுகாப்பாகவும் மரியாதையாகவும் வைத்திருக்கவும்",
        "misuse_body": "கடந்த 24 மணி நேரத்தில் உங்கள் {count} செய்திகள் பாதுகாப்பு விதிகளின் கீழ் குறிக்கப்பட்டன. தொடர்ந்தால் கணக்கு நிறுத்தப்படலாம்.",
        "misuse_terms": "சேவை விதிமுறைகளைப் படிக்கவும்",
        "misuse_appeal": "இது தவறு என நினைத்தால் {support} மூலம் மேல்முறையீடு செய்யலாம்.",
    },
    "te": {
        "hello": "నమస్కారం {name},",
        "footer_help": "సహాయం కోసం {support} కు రాయండి.",
        "footer_prefs": "ఐచ్ఛిక ఇమెయిల్ ఎంపికలు: {prefs_url}",
        "otp_subject": "మత్స్య ఇమెయిల్ ధృవీకరణ కోడ్",
        "otp_heading": "మీ ఇమెయిల్‌ను ధృవీకరించండి",
        "otp_body": "మీ మత్స్య ఖాతాను సక్రియం చేయడానికి {mins} నిమిషాల్లో ఈ 6-అంకెల కోడ్ నమోదు చేయండి.",
        "welcome_subject": "మత్స్యకు స్వాగతం",
        "welcome_heading": "స్వాగతం, {name}",
        "welcome_body": "మీ ఇమెయిల్ ధృవీకరించబడింది. ఇప్పుడు సముద్ర భద్రత, మ్యాప్, హెచ్చరికలను చూడవచ్చు.",
        "welcome_cta": "మత్స్యను తెరవండి",
        "signin_subject": "మీ మత్స్య ఖాతాలో కొత్త లాగిన్",
        "signin_heading": "కొత్త లాగిన్ గుర్తించబడింది",
        "signin_body": "కొత్త బ్రౌజర్, పరికరం లేదా స్థానం నుండి లాగిన్ జరిగింది.",
        "signin_time": "సమయం (IST)",
        "signin_place": "అంచనా స్థానం",
        "signin_browser": "బ్రౌజర్",
        "signin_os": "సిస్టమ్",
        "signin_not_you": "మీరు కాదా? పాస్‌వర్డ్ రీసెట్ చేయండి",
        "pwd_subject": "మీ మత్స్య పాస్‌వర్డ్ మార్చబడింది",
        "pwd_heading": "పాస్‌వర్డ్ నవీకరించబడింది",
        "pwd_body": "{time_ist} న మీ పాస్‌వర్డ్ మార్చబడింది. మీరు చేయకపోతే {support} కు సంప్రదించండి.",
        "loc_subject": "మత్స్య స్థాన భాగస్వామ్య రసీదు",
        "loc_heading": "స్థానం షేర్ చేయబడింది",
        "loc_body": "మత్స్యలో మీ స్థానం షేర్ చేయబడింది.",
        "loc_coords": "కోఆర్డినేట్లు",
        "loc_accuracy": "GPS ఖచ్చితత్వం",
        "loc_time": "సమయం (IST)",
        "loc_maps": "Google Maps లో తెరవండి",
        "sos_subject": "అత్యవసరం: మత్స్య SOS నమోదు ({sos_id})",
        "sos_heading": "SOS రికార్డు సేవ్ చేయబడింది",
        "sos_body": "మీ SOS ({sos_id}) అధికారుల కోసం నమోదైంది. మత్స్య రక్షణ బృందాన్ని పంపదు — వెంటనే 112 లేదా కోస్ట్ గార్డ్ 1554 కు కాల్ చేయండి.",
        "sos_call_reminder": "అత్యవసరంలో వెంటనే 112 లేదా కోస్ట్ గార్డ్ 1554 కు కాల్ చేయండి.",
        "fb_subject": "మత్స్యపై మీ అభిప్రాయానికి ధన్యవాదాలు",
        "fb_heading": "మీ అభిప్రాయం అందింది",
        "fb_body": "మత్స్యకు {rating}/5 రేటింగ్ ఇచ్చినందుకు ధన్యవాదాలు.",
        "export_subject": "మత్స్య డేటా ఎగుమతి నిర్ధారణ",
        "export_heading": "డేటా ఎగుమతి సిద్ధం",
        "export_body": "{time_ist} న మీ మత్స్య డేటా ఎగుమతి చేయబడింది. మీరు అభ్యర్థించకపోతే {support} కు సంప్రదించండి.",
        "delete_subject": "మీ మత్స్య ఖాతా తొలగించబడింది",
        "delete_heading": "ఖాతా తొలగించబడింది",
        "delete_body": "{time_ist} న మీ మత్స్య ఖాతా తొలగించబడింది. సహాయం కోసం {support} కు రాయండి.",
        "misuse_subject": "మత్స్య చాట్ వినియోగంపై ముఖ్యమైన నోటీసు",
        "misuse_heading": "దయచేసి మత్స్యను సురక్షితంగా ఉంచండి",
        "misuse_body": "గత 24 గంటల్లో మీ {count} సందేశాలు భద్రతా నియమాల కింద ఫ్లాగ్ అయ్యాయి. మళ్ళీ జరిగితే ఖాతా నిలిపివేయబడవచ్చు.",
        "misuse_terms": "సేవా నిబంధనలు చదవండి",
        "misuse_appeal": "ఇది పొరపాటు అనుకుంటే {support} కు అప్పీల్ చేయండి.",
    },
    "ml": {
        "hello": "നമസ്കാരം {name},",
        "footer_help": "സഹായത്തിന് {support} എന്ന വിലാസത്തിൽ എഴുതുക.",
        "footer_prefs": "ഐച്ഛിക ഇമെയിൽ മുൻഗണനകൾ: {prefs_url}",
        "otp_subject": "മത്സ്യ ഇമെയിൽ സ്ഥിരീകരണ കോഡ്",
        "otp_heading": "നിങ്ങളുടെ ഇമെയിൽ സ്ഥിരീകരിക്കുക",
        "otp_body": "നിങ്ങളുടെ മത്സ്യ അക്കൗണ്ട് സജീവമാക്കാൻ {mins} മിനിറ്റിനുള്ളിൽ ഈ 6 അക്ക കോഡ് നൽകുക.",
        "welcome_subject": "മത്സ്യയിലേക്ക് സ്വാഗതം",
        "welcome_heading": "സ്വാഗതം, {name}",
        "welcome_body": "നിങ്ങളുടെ ഇമെയിൽ സ്ഥിരീകരിച്ചു. ഇപ്പോൾ കടൽ സുരക്ഷ, മാപ്പ്, മുന്നറിയിപ്പുകൾ എന്നിവ പരിശോധിക്കാം.",
        "welcome_cta": "മത്സ്യ തുറക്കുക",
        "signin_subject": "നിങ്ങളുടെ മത്സ്യ അക്കൗണ്ടിൽ പുതിയ ലോഗിൻ",
        "signin_heading": "പുതിയ ലോഗിൻ കണ്ടെത്തി",
        "signin_body": "പുതിയ ബ്രൗസർ, ഉപകരണം അല്ലെങ്കിൽ സ്ഥലത്ത് നിന്ന് ലോഗിൻ നടന്നു.",
        "signin_time": "സമയം (IST)",
        "signin_place": "ഏകദേശ സ്ഥലം",
        "signin_browser": "ബ്രൗസർ",
        "signin_os": "സിസ്റ്റം",
        "signin_not_you": "നിങ്ങളല്ലേ? പാസ്‌വേഡ് റീസെറ്റ് ചെയ്യുക",
        "pwd_subject": "നിങ്ങളുടെ മത്സ്യ പാസ്‌വേഡ് മാറ്റി",
        "pwd_heading": "പാസ്‌വേഡ് പുതുക്കി",
        "pwd_body": "{time_ist} ന് നിങ്ങളുടെ പാസ്‌വേഡ് മാറ്റി. നിങ്ങളല്ല ചെയ്തതെങ്കിൽ {support} ബന്ധപ്പെടുക.",
        "loc_subject": "മത്സ്യ ലൊക്കേഷൻ പങ്കിടൽ രസീത്",
        "loc_heading": "ലൊക്കേഷൻ പങ്കിട്ടു",
        "loc_body": "മത്സ്യയിൽ നിങ്ങളുടെ ലൊക്കേഷൻ പങ്കിട്ടു.",
        "loc_coords": "നിർദ്ദേശാങ്കങ്ങൾ",
        "loc_accuracy": "GPS കൃത്യത",
        "loc_time": "സമയം (IST)",
        "loc_maps": "Google Maps-ൽ തുറക്കുക",
        "sos_subject": "അടിയന്തരം: മത്സ്യ SOS രേഖപ്പെടുത്തി ({sos_id})",
        "sos_heading": "SOS രേഖ സൂക്ഷിച്ചു",
        "sos_body": "നിങ്ങളുടെ SOS ({sos_id}) ഉദ്യോഗസ്ഥർക്കായി രേഖപ്പെടുത്തി. മത്സ്യ രക്ഷാപ്രവർത്തനം അയക്കില്ല — ഉടൻ 112 അല്ലെങ്കിൽ കോസ്റ്റ് ഗാർഡ് 1554 വിളിക്കുക.",
        "sos_call_reminder": "അടിയന്തരാവസ്ഥയിൽ ഉടൻ 112 അല്ലെങ്കിൽ കോസ്റ്റ് ഗാർഡ് 1554 വിളിക്കുക.",
        "fb_subject": "നിങ്ങളുടെ അഭിപ്രായത്തിന് നന്ദി — മത്സ്യ",
        "fb_heading": "അഭിപ്രായം ലഭിച്ചു",
        "fb_body": "മത്സ്യയ്ക്ക് {rating}/5 റേറ്റിംഗ് നൽകിയതിന് നന്ദി.",
        "export_subject": "മത്സ്യ ഡാറ്റ എക്സ്പോർട്ട് സ്ഥിരീകരണം",
        "export_heading": "ഡാറ്റ എക്സ്പോർട്ട് തയ്യാറായി",
        "export_body": "{time_ist} ന് നിങ്ങളുടെ മത്സ്യ ഡാറ്റ എക്സ്പോർട്ട് ചെയ്തു. നിങ്ങളല്ല ആവശ്യപ്പെട്ടതെങ്കിൽ {support} ബന്ധപ്പെടുക.",
        "delete_subject": "നിങ്ങളുടെ മത്സ്യ അക്കൗണ്ട് നീക്കം ചെയ്തു",
        "delete_heading": "അക്കൗണ്ട് നീക്കം ചെയ്തു",
        "delete_body": "{time_ist} ന് നിങ്ങളുടെ മത്സ്യ അക്കൗണ്ട് നിർജ്ജീവമാക്കി. സഹായത്തിന് {support} ബന്ധപ്പെടുക.",
        "misuse_subject": "മത്സ്യ ചാറ്റ് ഉപയോഗത്തെക്കുറിച്ചുള്ള അറിയിപ്പ്",
        "misuse_heading": "ദയവായി മത്സ്യ സുരക്ഷിതമായി ഉപയോഗിക്കുക",
        "misuse_body": "കഴിഞ്ഞ 24 മണിക്കൂറിൽ നിങ്ങളുടെ {count} സന്ദേശങ്ങൾ ഫ്ലാഗ് ചെയ്തു. തുടർന്നാൽ അക്കൗണ്ട് സസ്പെൻഡ് ചെയ്തേക്കാം.",
        "misuse_terms": "സേവന നിബന്ധനകൾ വായിക്കുക",
        "misuse_appeal": "ഇത് തെറ്റാണെന്ന് തോന്നിയാൽ {support} വഴി അപ്പീൽ ചെയ്യാം.",
    },
    "bn": {
        "hello": "নমস্কার {name},",
        "footer_help": "সহায়তার জন্য {support}-এ লিখুন।",
        "footer_prefs": "ঐচ্ছিক ইমেইল পছন্দ: {prefs_url}",
        "otp_subject": "মৎস্য ইমেইল যাচাইকরণ কোড",
        "otp_heading": "আপনার ইমেইল যাচাই করুন",
        "otp_body": "আপনার মৎস্য অ্যাকাউন্ট সক্রিয় করতে {mins} মিনিটের মধ্যে এই ৬-সংখ্যার কোডটি দিন।",
        "welcome_subject": "মৎস্য-এ স্বাগতম",
        "welcome_heading": "স্বাগতম, {name}",
        "welcome_body": "আপনার ইমেইল যাচাই সম্পন্ন হয়েছে। এখন আপনি সমুদ্র নিরাপত্তা, মানচিত্র ও সতর্কতা দেখতে পারবেন।",
        "welcome_cta": "মৎস্য খুলুন",
        "signin_subject": "আপনার মৎস্য অ্যাকাউন্টে নতুন লগইন",
        "signin_heading": "নতুন লগইন শনাক্ত হয়েছে",
        "signin_body": "নতুন ব্রাউজার, ডিভাইস বা অবস্থান থেকে লগইন করা হয়েছে।",
        "signin_time": "সময় (IST)",
        "signin_place": "আনুমানিক স্থান",
        "signin_browser": "ব্রাউজার",
        "signin_os": "সিস্টেম",
        "signin_not_you": "আপনি নন? পাসওয়ার্ড রিসেট করুন",
        "pwd_subject": "আপনার মৎস্য পাসওয়ার্ড পরিবর্তন করা হয়েছে",
        "pwd_heading": "পাসওয়ার্ড আপডেট হয়েছে",
        "pwd_body": "{time_ist}-এ আপনার পাসওয়ার্ড পরিবর্তন করা হয়েছে। আপনি না করে থাকলে {support}-এ যোগাযোগ করুন।",
        "loc_subject": "মৎস্য অবস্থান শেয়ার রসিদ",
        "loc_heading": "অবস্থান শেয়ার করা হয়েছে",
        "loc_body": "মৎস্য-এ আপনার অবস্থান শেয়ার করা হয়েছে।",
        "loc_coords": "স্থানাঙ্ক",
        "loc_accuracy": "GPS নির্ভুলতা",
        "loc_time": "সময় (IST)",
        "loc_maps": "Google Maps-এ খুলুন",
        "sos_subject": "জরুরি: মৎস্য SOS নথিভুক্ত ({sos_id})",
        "sos_heading": "SOS রেকর্ড সংরক্ষিত হয়েছে",
        "sos_body": "আপনার SOS ({sos_id}) কর্মকর্তাদের জন্য নথিভুক্ত হয়েছে। মৎস্য উদ্ধারদল পাঠায় না — অবিলম্বে 112 বা কোস্ট গার্ড 1554-এ কল করুন।",
        "sos_call_reminder": "জরুরি অবস্থায় অবিলম্বে 112 বা কোস্ট গার্ড 1554-এ কল করুন।",
        "fb_subject": "মৎস্য-এ আপনার মতামতের জন্য ধন্যবাদ",
        "fb_heading": "আপনার মতামত পাওয়া গেছে",
        "fb_body": "মৎস্য-কে {rating}/5 রেটিং দেওয়ার জন্য ধন্যবাদ।",
        "export_subject": "মৎস্য ডেটা এক্সপোর্ট নিশ্চিতকরণ",
        "export_heading": "ডেটা এক্সপোর্ট সম্পন্ন",
        "export_body": "{time_ist}-এ আপনার মৎস্য ডেটা এক্সপোর্ট করা হয়েছে। আপনি অনুরোধ না করে থাকলে {support}-এ লিখুন।",
        "delete_subject": "আপনার মৎস্য অ্যাকাউন্ট মুছে ফেলা হয়েছে",
        "delete_heading": "অ্যাকাউন্ট মুছে ফেলা হয়েছে",
        "delete_body": "{time_ist}-এ আপনার মৎস্য অ্যাকাউন্ট নিষ্ক্রিয় করা হয়েছে। সাহায্যের জন্য {support}-এ লিখুন।",
        "misuse_subject": "মৎস্য চ্যাট ব্যবহার সংক্রান্ত গুরুত্বপূর্ণ বিজ্ঞপ্তি",
        "misuse_heading": "অনুগ্রহ করে মৎস্য নিরাপদ ও সম্মানজনক রাখুন",
        "misuse_body": "গত ২৪ ঘণ্টায় আপনার {count}টি বার্তা নিরাপত্তা নীতিমালায় ফ্ল্যাগ হয়েছে। বারবার অপব্যবহারে অ্যাকাউন্ট স্থগিত হতে পারে।",
        "misuse_terms": "সেবার শর্তাবলী পড়ুন",
        "misuse_appeal": "ভুল মনে হলে {support}-এ আপিল করতে পারেন।",
    },
    "kn": {
        "hello": "ನಮಸ್ಕಾರ {name},",
        "footer_help": "ಸಹಾಯಕ್ಕಾಗಿ {support} ಗೆ ಬರೆಯಿರಿ.",
        "footer_prefs": "ಐಚ್ಛಿಕ ಇಮೇಲ್ ಆದ್ಯತೆಗಳು: {prefs_url}",
        "otp_subject": "ಮತ್ಸ್ಯ ಇಮೇಲ್ ಪರಿಶೀಲನಾ ಕೋಡ್",
        "otp_heading": "ನಿಮ್ಮ ಇಮೇಲ್ ಪರಿಶೀಲಿಸಿ",
        "otp_body": "ನಿಮ್ಮ ಮತ್ಸ್ಯ ಖಾತೆಯನ್ನು ಸಕ್ರಿಯಗೊಳಿಸಲು {mins} ನಿಮಿಷಗಳಲ್ಲಿ ಈ 6 ಅಂಕಿಯ ಕೋಡ್ ನಮೂದಿಸಿ.",
        "welcome_subject": "ಮತ್ಸ್ಯಕ್ಕೆ ಸ್ವಾಗತ",
        "welcome_heading": "ಸ್ವಾಗತ, {name}",
        "welcome_body": "ನಿಮ್ಮ ಇಮೇಲ್ ಪರಿಶೀಲಿಸಲಾಗಿದೆ. ಈಗ ಸಮುದ್ರ ಸುರಕ್ಷತೆ, ನಕ್ಷೆ ಮತ್ತು ಎಚ್ಚರಿಕೆಗಳನ್ನು ನೋಡಬಹುದು.",
        "welcome_cta": "ಮತ್ಸ್ಯ ತೆರೆಯಿರಿ",
        "signin_subject": "ನಿಮ್ಮ ಮತ್ಸ್ಯ ಖಾತೆಯಲ್ಲಿ ಹೊಸ ಲಾಗಿನ್",
        "signin_heading": "ಹೊಸ ಲಾಗಿನ್ ಪತ್ತೆಯಾಗಿದೆ",
        "signin_body": "ಹೊಸ ಬ್ರೌಸರ್, ಸಾಧನ ಅಥವಾ ಸ್ಥಳದಿಂದ ಲಾಗಿನ್ ಆಗಿದೆ.",
        "signin_time": "ಸಮಯ (IST)",
        "signin_place": "ಅಂದಾಜು ಸ್ಥಳ",
        "signin_browser": "ಬ್ರೌಸರ್",
        "signin_os": "ಸಿಸ್ಟಮ್",
        "signin_not_you": "ನೀವಲ್ಲವೇ? ಪಾಸ್‌ವರ್ಡ್ ರೀಸೆಟ್ ಮಾಡಿ",
        "pwd_subject": "ನಿಮ್ಮ ಮತ್ಸ್ಯ ಪಾಸ್‌ವರ್ಡ್ ಬದಲಾಯಿಸಲಾಗಿದೆ",
        "pwd_heading": "ಪಾಸ್‌ವರ್ಡ್ ನವೀಕರಿಸಲಾಗಿದೆ",
        "pwd_body": "{time_ist} ರಂದು ನಿಮ್ಮ ಪಾಸ್‌ವರ್ಡ್ ಬದಲಾಯಿಸಲಾಗಿದೆ. ನೀವಲ್ಲದಿದ್ದರೆ {support} ಸಂಪರ್ಕಿಸಿ.",
        "loc_subject": "ಮತ್ಸ್ಯ ಸ್ಥಳ ಹಂಚಿಕೆ ರಸೀದಿ",
        "loc_heading": "ಸ್ಥಳ ಹಂಚಲಾಗಿದೆ",
        "loc_body": "ಮತ್ಸ್ಯದಲ್ಲಿ ನಿಮ್ಮ ಸ್ಥಳವನ್ನು ಹಂಚಿಕೊಳ್ಳಲಾಗಿದೆ.",
        "loc_coords": "ನಿರ್ದೇಶಾಂಕಗಳು",
        "loc_accuracy": "GPS ನಿಖರತೆ",
        "loc_time": "ಸಮಯ (IST)",
        "loc_maps": "Google Maps ನಲ್ಲಿ ತೆರೆಯಿರಿ",
        "sos_subject": "ತುರ್ತು: ಮತ್ಸ್ಯ SOS ದಾಖಲಾಗಿದೆ ({sos_id})",
        "sos_heading": "SOS ದಾಖಲೆ ಉಳಿಸಲಾಗಿದೆ",
        "sos_body": "ನಿಮ್ಮ SOS ({sos_id}) ಅಧಿಕಾರಿಗಳಿಗಾಗಿ ದಾಖಲಾಗಿದೆ. ಮತ್ಸ್ಯ ರಕ್ಷಣಾ ತಂಡ ಕಳುಹಿಸುವುದಿಲ್ಲ — ತಕ್ಷಣ 112 ಅಥವಾ ಕೋಸ್ಟ್ ಗಾರ್ಡ್ 1554 ಗೆ ಕರೆ ಮಾಡಿ.",
        "sos_call_reminder": "ತುರ್ತು ಪರಿಸ್ಥಿತಿಯಲ್ಲಿ ತಕ್ಷಣ 112 ಅಥವಾ ಕೋಸ್ಟ್ ಗಾರ್ಡ್ 1554 ಗೆ ಕರೆ ಮಾಡಿ.",
        "fb_subject": "ಮತ್ಸ್ಯ ಪ್ರತಿಕ್ರಿಯೆಗೆ ಧನ್ಯವಾದಗಳು",
        "fb_heading": "ನಿಮ್ಮ ಪ್ರತಿಕ್ರಿಯೆ ತಲುಪಿದೆ",
        "fb_body": "ಮತ್ಸ್ಯಕ್ಕೆ {rating}/5 ರೇಟಿಂಗ್ ನೀಡಿದ್ದಕ್ಕಾಗಿ ಧನ್ಯವಾದಗಳು.",
        "export_subject": "ಮತ್ಸ್ಯ ಡೇಟಾ ರಫ್ತು ದೃಢೀಕರಣ",
        "export_heading": "ಡೇಟಾ ರಫ್ತು ಸಿದ್ಧ",
        "export_body": "{time_ist} ರಂದು ನಿಮ್ಮ ಮತ್ಸ್ಯ ಡೇಟಾ ರಫ್ತು ಮಾಡಲಾಗಿದೆ. ನೀವು ವಿನಂತಿಸದಿದ್ದರೆ {support} ಸಂಪರ್ಕಿಸಿ.",
        "delete_subject": "ನಿಮ್ಮ ಮತ್ಸ್ಯ ಖಾತೆಯನ್ನು ಅಳಿಸಲಾಗಿದೆ",
        "delete_heading": "ಖಾತೆ ಅಳಿಸಲಾಗಿದೆ",
        "delete_body": "{time_ist} ರಂದು ನಿಮ್ಮ ಮತ್ಸ್ಯ ಖಾತೆಯನ್ನು ನಿಷ್ಕ್ರಿಯಗೊಳಿಸಲಾಗಿದೆ. ಸಹಾಯಕ್ಕಾಗಿ {support} ಸಂಪರ್ಕಿಸಿ.",
        "misuse_subject": "ಮತ್ಸ್ಯ ಚಾಟ್ ಬಳಕೆ ಕುರಿತು ಪ್ರಮುಖ ಸೂಚನೆ",
        "misuse_heading": "ದಯವಿಟ್ಟು ಮತ್ಸ್ಯವನ್ನು ಸುರಕ್ಷಿತವಾಗಿ ಬಳಸಿ",
        "misuse_body": "ಕಳೆದ 24 ಗಂಟೆಗಳಲ್ಲಿ ನಿಮ್ಮ {count} ಸಂದೇಶಗಳನ್ನು ಫ್ಲ್ಯಾಗ್ ಮಾಡಲಾಗಿದೆ. ಪುನರಾವರ್ತಿಸಿದರೆ ಖಾತೆ ಅಮಾನತುಗೊಳ್ಳಬಹುದು.",
        "misuse_terms": "ಸೇವಾ ನಿಯಮಗಳನ್ನು ಓದಿ",
        "misuse_appeal": "ಇದು ತಪ್ಪು ಎನಿಸಿದರೆ {support} ಮೂಲಕ ಮನವಿ ಮಾಡಿ.",
    },
    "or": {
        "hello": "ନମସ୍କାର {name},",
        "footer_help": "ସାହାଯ୍ୟ ପାଇଁ {support} ରେ ଲେଖନ୍ତୁ।",
        "footer_prefs": "ଐଚ୍ଛିକ ଇମେଲ୍ ପସନ୍ଦ: {prefs_url}",
        "otp_subject": "ମତ୍ସ୍ୟ ଇମେଲ୍ ଯାଞ୍ଚ କୋଡ୍",
        "otp_heading": "ଆପଣଙ୍କ ଇମେଲ୍ ଯାଞ୍ଚ କରନ୍ତୁ",
        "otp_body": "ଆପଣଙ୍କ ମତ୍ସ୍ୟ ଖାତା ସକ୍ରିୟ କରିବାକୁ {mins} ମିନିଟ୍ ମଧ୍ୟରେ ଏହି 6 ଅଙ୍କ କୋଡ୍ ଦିଅନ୍ତୁ।",
        "welcome_subject": "ମତ୍ସ୍ୟକୁ ସ୍ୱାଗତ",
        "welcome_heading": "ସ୍ୱାଗତ, {name}",
        "welcome_body": "ଆପଣଙ୍କ ଇମେଲ୍ ଯାଞ୍ଚ ହୋଇଯାଇଛି। ବର୍ତ୍ତମାନ ସମୁଦ୍ର ସୁରକ୍ଷା, ମାନଚିତ୍ର ଏବଂ ସତର୍କତା ଦେଖିପାରିବେ।",
        "welcome_cta": "ମତ୍ସ୍ୟ ଖୋଲନ୍ତୁ",
        "signin_subject": "ଆପଣଙ୍କ ମତ୍ସ୍ୟ ଖାତାରେ ନୂଆ ଲଗଇନ୍",
        "signin_heading": "ନୂଆ ଲଗଇନ୍ ଚିହ୍ନଟ",
        "signin_body": "ଏକ ନୂଆ ବ୍ରାଉଜର୍, ଡିଭାଇସ୍ କିମ୍ବା ସ୍ଥାନରୁ ଲଗଇନ୍ ହୋଇଛି।",
        "signin_time": "ସମୟ (IST)",
        "signin_place": "ଆନୁମାନିକ ସ୍ଥାନ",
        "signin_browser": "ବ୍ରାଉଜର୍",
        "signin_os": "ସିଷ୍ଟମ୍",
        "signin_not_you": "ଆପଣ ନୁହଁନ୍ତି? ପାସୱାର୍ଡ ରିସେଟ୍ କରନ୍ତୁ",
        "pwd_subject": "ଆପଣଙ୍କ ମତ୍ସ୍ୟ ପାସୱାର୍ଡ ବଦଳାଯାଇଛି",
        "pwd_heading": "ପାସୱାର୍ଡ ଅପଡେଟ୍ ହୋଇଛି",
        "pwd_body": "{time_ist} ରେ ଆପଣଙ୍କ ପାସୱାର୍ଡ ବଦଳାଯାଇଛି। ଆପଣ କରିନଥିଲେ {support} ସହ ଯୋଗାଯୋଗ କରନ୍ତୁ।",
        "loc_subject": "ମତ୍ସ୍ୟ ଅବସ୍ଥାନ ସେୟାର ରସିଦ୍",
        "loc_heading": "ଅବସ୍ଥାନ ସେୟାର ହୋଇଛି",
        "loc_body": "ମତ୍ସ୍ୟରେ ଆପଣଙ୍କ ଅବସ୍ଥାନ ସେୟାର କରାଯାଇଛି।",
        "loc_coords": "ସ୍ଥାନାଙ୍କ",
        "loc_accuracy": "GPS ସଠିକତା",
        "loc_time": "ସମୟ (IST)",
        "loc_maps": "Google Maps ରେ ଖୋଲନ୍ତୁ",
        "sos_subject": "ଜରୁରୀ: ମତ୍ସ୍ୟ SOS ପଞ୍ଜୀକୃତ ({sos_id})",
        "sos_heading": "SOS ରେକର୍ଡ ସଂରକ୍ଷିତ",
        "sos_body": "ଆପଣଙ୍କ SOS ({sos_id}) ଅଧିକାରୀମାନଙ୍କ ପାଇଁ ପଞ୍ଜୀକୃତ ହୋଇଛି। ମତ୍ସ୍ୟ ଉଦ୍ଧାର ଦଳ ପଠାଏ ନାହିଁ — ତୁରନ୍ତ 112 କିମ୍ବା କୋଷ୍ଟ ଗାର୍ଡ 1554 କୁ କଲ୍ କରନ୍ତୁ।",
        "sos_call_reminder": "ଜରୁରୀ ସମୟରେ ତୁରନ୍ତ 112 କିମ୍ବା କୋଷ୍ଟ ଗାର୍ଡ 1554 କୁ କଲ୍ କରନ୍ତୁ।",
        "fb_subject": "ମତ୍ସ୍ୟ ମତାମତ ପାଇଁ ଧନ୍ୟବାଦ",
        "fb_heading": "ଆପଣଙ୍କ ମତାମତ ମିଳିଛି",
        "fb_body": "ମତ୍ସ୍ୟକୁ {rating}/5 ରେଟିଂ ଦେଇଥିବାରୁ ଧନ୍ୟବାଦ।",
        "export_subject": "ମତ୍ସ୍ୟ ତଥ୍ୟ ରପ୍ତାନି ନିଶ୍ଚିତକରଣ",
        "export_heading": "ତଥ୍ୟ ରପ୍ତାନି ପ୍ରସ୍ତୁତ",
        "export_body": "{time_ist} ରେ ଆପଣଙ୍କ ମତ୍ସ୍ୟ ତଥ୍ୟ ରପ୍ତାନି ହୋଇଛି। ଆପଣ ଅନୁରୋଧ କରିନଥିଲେ {support} ରେ ଲେଖନ୍ତୁ।",
        "delete_subject": "ଆପଣଙ୍କ ମତ୍ସ୍ୟ ଖାତା ହଟାଯାଇଛି",
        "delete_heading": "ଖାତା ହଟାଯାଇଛି",
        "delete_body": "{time_ist} ରେ ଆପଣଙ୍କ ମତ୍ସ୍ୟ ଖାତା ବନ୍ଦ କରାଯାଇଛି। ସାହାଯ୍ୟ ପାଇଁ {support} ରେ ଲେଖନ୍ତୁ।",
        "misuse_subject": "ମତ୍ସ୍ୟ ଚାଟ୍ ବ୍ୟବହାର ବିଷୟରେ ଗୁରୁତ୍ୱପୂର୍ଣ୍ଣ ସୂଚନା",
        "misuse_heading": "ଦୟାକରି ମତ୍ସ୍ୟକୁ ସୁରକ୍ଷିତ ରଖନ୍ତୁ",
        "misuse_body": "ଗତ 24 ଘଣ୍ଟାରେ ଆପଣଙ୍କ {count}ଟି ବାର୍ତ୍ତା ଫ୍ଲାଗ୍ ହୋଇଛି। ବାରମ୍ବାର ଅପବ୍ୟବହାରରେ ଖାତା ସ୍ଥଗିତ ହୋଇପାରେ।",
        "misuse_terms": "ସେବା ସର୍ତ୍ତାବଳୀ ପଢ଼ନ୍ତୁ",
        "misuse_appeal": "ଭୁଲ୍ ହୋଇଥିଲେ {support} ରେ ଅପିଲ୍ କରନ୍ତୁ।",
    },
    "pa": {
        "hello": "ਸਤ ਸ੍ਰੀ ਅਕਾਲ {name},",
        "footer_help": "ਮਦਦ ਲਈ {support} 'ਤੇ ਲਿਖੋ।",
        "footer_prefs": "ਵਿਕਲਪਿਕ ਈਮੇਲ ਤਰਜੀਹਾਂ: {prefs_url}",
        "otp_subject": "ਮਤਸਿਆ ਈਮੇਲ ਤਸਦੀਕ ਕੋਡ",
        "otp_heading": "ਆਪਣੀ ਈਮੇਲ ਤਸਦੀਕ ਕਰੋ",
        "otp_body": "ਆਪਣਾ ਮਤਸਿਆ ਖਾਤਾ ਸਰਗਰਮ ਕਰਨ ਲਈ {mins} ਮਿੰਟਾਂ ਵਿੱਚ ਇਹ 6-ਅੰਕੀ ਕੋਡ ਦਰਜ ਕਰੋ।",
        "welcome_subject": "ਮਤਸਿਆ ਵਿੱਚ ਤੁਹਾਡਾ ਸਵਾਗਤ ਹੈ",
        "welcome_heading": "ਸਵਾਗਤ ਹੈ, {name}",
        "welcome_body": "ਤੁਹਾਡੀ ਈਮੇਲ ਤਸਦੀਕ ਹੋ ਗਈ ਹੈ। ਹੁਣ ਤੁਸੀਂ ਸਮੁੰਦਰੀ ਸੁਰੱਖਿਆ, ਨਕਸ਼ਾ ਅਤੇ ਚੇਤਾਵਨੀਆਂ ਵੇਖ ਸਕਦੇ ਹੋ।",
        "welcome_cta": "ਮਤਸਿਆ ਖੋਲ੍ਹੋ",
        "signin_subject": "ਤੁਹਾਡੇ ਮਤਸਿਆ ਖਾਤੇ ਵਿੱਚ ਨਵਾਂ ਲੌਗਇਨ",
        "signin_heading": "ਨਵਾਂ ਲੌਗਇਨ ਮਿਲਿਆ",
        "signin_body": "ਨਵੇਂ ਬ੍ਰਾਊਜ਼ਰ, ਡਿਵਾਈਸ ਜਾਂ ਥਾਂ ਤੋਂ ਲੌਗਇਨ ਕੀਤਾ ਗਿਆ ਹੈ।",
        "signin_time": "ਸਮਾਂ (IST)",
        "signin_place": "ਅੰਦਾਜ਼ਨ ਥਾਂ",
        "signin_browser": "ਬ੍ਰਾਊਜ਼ਰ",
        "signin_os": "ਸਿਸਟਮ",
        "signin_not_you": "ਇਹ ਤੁਸੀਂ ਨਹੀਂ ਹੋ? ਪਾਸਵਰਡ ਰੀਸੈੱਟ ਕਰੋ",
        "pwd_subject": "ਤੁਹਾਡਾ ਮਤਸਿਆ ਪਾਸਵਰਡ ਬਦਲ ਦਿੱਤਾ ਗਿਆ ਹੈ",
        "pwd_heading": "ਪਾਸਵਰਡ ਅਪਡੇਟ ਹੋਇਆ",
        "pwd_body": "{time_ist} ਨੂੰ ਤੁਹਾਡਾ ਪਾਸਵਰਡ ਬਦਲਿਆ ਗਿਆ। ਜੇ ਇਹ ਤੁਸੀਂ ਨਹੀਂ ਕੀਤਾ ਤਾਂ {support} 'ਤੇ ਸੰਪਰਕ ਕਰੋ।",
        "loc_subject": "ਮਤਸਿਆ ਟਿਕਾਣਾ ਸਾਂਝਾ ਰਸੀਦ",
        "loc_heading": "ਟਿਕਾਣਾ ਸਾਂਝਾ ਕੀਤਾ ਗਿਆ",
        "loc_body": "ਮਤਸਿਆ 'ਤੇ ਤੁਹਾਡਾ ਟਿਕਾਣਾ ਸਾਂਝਾ ਕੀਤਾ ਗਿਆ ਹੈ।",
        "loc_coords": "ਨਿਰਦੇਸ਼ਾਂਕ",
        "loc_accuracy": "GPS ਸਟੀਕਤਾ",
        "loc_time": "ਸਮਾਂ (IST)",
        "loc_maps": "Google Maps ਵਿੱਚ ਖੋਲ੍ਹੋ",
        "sos_subject": "ਐਮਰਜੈਂਸੀ: ਮਤਸਿਆ SOS ਦਰਜ ({sos_id})",
        "sos_heading": "SOS ਰਿਕਾਰਡ ਸੰਭਾਲਿਆ ਗਿਆ",
        "sos_body": "ਤੁਹਾਡਾ SOS ({sos_id}) ਅਧਿਕਾਰੀਆਂ ਲਈ ਦਰਜ ਕੀਤਾ ਗਿਆ ਹੈ। ਮਤਸਿਆ ਬਚਾਅ ਟੀਮ ਨਹੀਂ ਭੇਜਦਾ — ਤੁਰੰਤ 112 ਜਾਂ ਕੋਸਟ ਗਾਰਡ 1554 'ਤੇ ਕਾਲ ਕਰੋ।",
        "sos_call_reminder": "ਐਮਰਜੈਂਸੀ ਵਿੱਚ ਤੁਰੰਤ 112 ਜਾਂ ਕੋਸਟ ਗਾਰਡ 1554 'ਤੇ ਕਾਲ ਕਰੋ।",
        "fb_subject": "ਮਤਸਿਆ ਫੀਡਬੈਕ ਲਈ ਧੰਨਵਾਦ",
        "fb_heading": "ਤੁਹਾਡਾ ਫੀਡਬੈਕ ਮਿਲ ਗਿਆ",
        "fb_body": "ਮਤਸਿਆ ਨੂੰ {rating}/5 ਰੇਟਿੰਗ ਦੇਣ ਲਈ ਧੰਨਵਾਦ।",
        "export_subject": "ਮਤਸਿਆ ਡਾਟਾ ਐਕਸਪੋਰਟ ਪੁਸ਼ਟੀ",
        "export_heading": "ਡਾਟਾ ਐਕਸਪੋਰਟ ਤਿਆਰ",
        "export_body": "{time_ist} ਨੂੰ ਤੁਹਾਡਾ ਮਤਸਿਆ ਡਾਟਾ ਐਕਸਪੋਰਟ ਹੋਇਆ। ਜੇ ਤੁਸੀਂ ਬੇਨਤੀ ਨਹੀਂ ਕੀਤੀ ਤਾਂ {support} 'ਤੇ ਲਿਖੋ।",
        "delete_subject": "ਤੁਹਾਡਾ ਮਤਸਿਆ ਖਾਤਾ ਮਿਟਾ ਦਿੱਤਾ ਗਿਆ ਹੈ",
        "delete_heading": "ਖਾਤਾ ਮਿਟਾਇਆ ਗਿਆ",
        "delete_body": "{time_ist} ਨੂੰ ਤੁਹਾਡਾ ਮਤਸਿਆ ਖਾਤਾ ਬੰਦ ਕਰ ਦਿੱਤਾ ਗਿਆ। ਮਦਦ ਲਈ {support} 'ਤੇ ਲਿਖੋ।",
        "misuse_subject": "ਮਤਸਿਆ ਚੈਟ ਵਰਤੋਂ ਬਾਰੇ ਜ਼ਰੂਰੀ ਸੂਚਨਾ",
        "misuse_heading": "ਕਿਰਪਾ ਕਰਕੇ ਮਤਸਿਆ ਨੂੰ ਸੁਰੱਖਿਅਤ ਰੱਖੋ",
        "misuse_body": "ਪਿਛਲੇ 24 ਘੰਟਿਆਂ ਵਿੱਚ ਤੁਹਾਡੇ {count} ਸੁਨੇਹੇ ਫਲੈਗ ਹੋਏ ਹਨ। ਵਾਰ-ਵਾਰ ਦੁਰਵਰਤੋਂ ਨਾਲ ਖਾਤਾ ਮੁਅੱਤਲ ਹੋ ਸਕਦਾ ਹੈ।",
        "misuse_terms": "ਸੇਵਾ ਦੀਆਂ ਸ਼ਰਤਾਂ ਪੜ੍ਹੋ",
        "misuse_appeal": "ਜੇ ਇਹ ਗਲਤੀ ਲੱਗੇ ਤਾਂ {support} 'ਤੇ ਅਪੀਲ ਕਰੋ।",
    },
}


def _norm_lang(lang: str | None) -> str:
    code = (lang or "en").strip().lower().split("-")[0].split("_")[0]
    return code if code in _EMAIL_STRINGS else "en"


def _strings(lang: str | None) -> dict[str, str]:
    return _EMAIL_STRINGS[_norm_lang(lang)]


def get_public_base_url() -> str:
    configured = os.getenv("PUBLIC_BASE_URL", "").strip()
    return (configured or DEFAULT_PUBLIC_BASE_URL).rstrip("/")


def format_ist_time(dt: datetime | None = None) -> str:
    value = dt or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST")


def parse_user_agent(user_agent: str | None) -> tuple[str, str, str]:
    """Extract (browser_name, os_name, device_name) from User-Agent string."""
    ua = (user_agent or "").strip()
    low = ua.lower()

    if "edg/" in low or "edge/" in low:
        browser = "Edge"
    elif "opr/" in low or "opera" in low:
        browser = "Opera"
    elif "samsungbrowser" in low:
        browser = "Samsung Internet"
    elif "firefox/" in low or "fxios/" in low:
        browser = "Firefox"
    elif "chrome/" in low or "crios/" in low:
        browser = "Chrome"
    elif "safari/" in low:
        browser = "Safari"
    else:
        browser = "Unknown browser"

    if "iphone" in low or "ipad" in low or "ios" in low:
        os_name = "iOS"
    elif "android" in low:
        os_name = "Android"
    elif "windows" in low:
        os_name = "Windows"
    elif "macintosh" in low or "mac os" in low:
        os_name = "macOS"
    elif "linux" in low:
        os_name = "Linux"
    else:
        os_name = "Unknown OS"

    if browser == "Unknown browser" and os_name == "Unknown OS":
        device = "Web Browser"
    elif browser == "Unknown browser":
        device = f"{os_name} Device"
    elif os_name == "Unknown OS":
        device = browser
    else:
        device = f"{browser} on {os_name}"
    return browser, os_name, device


def extract_approx_location(headers: Mapping[str, str] | None = None) -> str:
    """Derive approximate city/country from trusted proxy/CDN headers without external lookups."""
    if not headers:
        return "Unknown city"
    lower = {k.lower(): v.strip() for k, v in headers.items() if isinstance(v, str) and v.strip()}
    city = (
        lower.get("cf-ipcity")
        or lower.get("x-vercel-ip-city")
        or lower.get("x-geo-city")
        or ""
    )
    country = (
        lower.get("cf-ipcountry")
        or lower.get("x-vercel-ip-country")
        or lower.get("x-geo-country")
        or ""
    )
    parts = [p for p in (city, country) if p and p.upper() != "XX"]
    return ", ".join(parts) if parts else "Unknown city"


def is_new_login_context(
    db: Session,
    user_id: str,
    *,
    browser_name: str,
    os_name: str,
    approx_location: str,
) -> bool:
    """Return True only when user has prior sessions and browser, OS/device, or city is new."""
    prior = (
        db.query(DeviceSession)
        .filter(DeviceSession.user_id == user_id)
        .all()
    )
    if not prior:
        return False

    norm_browser = browser_name.strip().lower()
    norm_os = os_name.strip().lower()
    norm_loc = approx_location.strip().lower()

    for sess in prior:
        prev_b = (sess.browser_name or "").strip().lower()
        prev_o = (sess.os_name or "").strip().lower()
        prev_l = (sess.approx_location or "").strip().lower()
        if not prev_b and not prev_o and sess.user_agent:
            pb, po, _ = parse_user_agent(sess.user_agent)
            prev_b, prev_o = pb.lower(), po.lower()
        same_browser = prev_b == norm_browser
        same_os = prev_o == norm_os
        same_loc = (prev_l == norm_loc) or (not prev_l and norm_loc == "unknown city")
        if same_browser and same_os and same_loc:
            return False
    return True


def render_matsya_branded_email(
    *,
    lang: str,
    heading: str,
    greeting_name: str | None,
    body_paragraphs: list[str],
    details: list[tuple[str, str]] | None = None,
    highlight_box: str | None = None,
    cta_label: str | None = None,
    cta_url: str | None = None,
    include_prefs_link: bool = False,
) -> tuple[str, str]:
    """Render branded Matsya plain-text + HTML email with zero remote images or tracking pixels."""
    code = _norm_lang(lang)
    s = _strings(code)
    app_display = LOCALIZED_APP_NAMES.get(code, APP_NAME)
    support = get_support_email()
    prefs_url = f"{get_public_base_url()}/settings/notifications"
    greeting = s["hello"].format(name=(greeting_name or "there").strip() or "there")

    # Plain-text version
    text_lines = [greeting, "", heading, ""]
    text_lines.extend(body_paragraphs)
    if highlight_box:
        text_lines.extend(["", highlight_box])
    if details:
        text_lines.append("")
        for k, v in details:
            text_lines.append(f"{k}: {v}")
    if cta_label and cta_url:
        text_lines.extend(["", f"{cta_label}: {cta_url}"])
    text_lines.extend(["", s["footer_help"].format(support=support)])
    if include_prefs_link:
        text_lines.append(s["footer_prefs"].format(prefs_url=prefs_url))
    text_body = "\n".join(text_lines) + "\n"

    # Branded HTML version (no external images, no tracking pixels)
    safe_app = html.escape(app_display)
    safe_powered = html.escape(POWERED_BY)
    safe_heading = html.escape(heading)
    safe_greeting = html.escape(greeting)
    safe_support = html.escape(support)

    paras_html = "".join(
        f'<p style="margin:0 0 14px 0;font-size:14px;line-height:1.6;color:#12232B;">{html.escape(p)}</p>'
        for p in body_paragraphs
    )
    box_html = ""
    if highlight_box:
        box_html = (
            '<div style="margin:0 0 18px 0;background-color:#F2FAF8;border:1px solid #2FB5A3;'
            'border-radius:8px;padding:14px 16px;font-family:\'Courier New\',Courier,monospace;'
            f'font-size:20px;font-weight:700;letter-spacing:2px;text-align:center;color:#12232B;">'
            f"{html.escape(highlight_box)}</div>"
        )
    details_html = ""
    if details:
        rows = "".join(
            f'<tr><td style="padding:7px 10px;font-size:13px;color:#3B545E;font-weight:600;border-bottom:1px solid #E2F1ED;">{html.escape(k)}</td>'
            f'<td style="padding:7px 10px;font-size:13px;color:#12232B;border-bottom:1px solid #E2F1ED;">{html.escape(v)}</td></tr>'
            for k, v in details
        )
        details_html = (
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" '
            f'style="border:1px solid #E2F1ED;border-radius:8px;margin:0 0 18px 0;">{rows}</table>'
        )
    cta_html = ""
    if cta_label and cta_url:
        cta_html = (
            '<div style="margin:0 0 18px 0;">'
            f'<a href="{html.escape(cta_url)}" style="display:inline-block;background-color:#2FB5A3;'
            'color:#FFFFFF;text-decoration:none;font-size:14px;font-weight:700;padding:11px 18px;'
            f'border-radius:8px;">{html.escape(cta_label)}</a></div>'
        )
    prefs_html = ""
    if include_prefs_link:
        prefs_html = (
            f'<div style="margin-top:6px;font-size:11px;color:#55707A;">'
            f'<a href="{html.escape(prefs_url)}" style="color:#2FB5A3;text-decoration:underline;">'
            f"{html.escape(s['footer_prefs'].format(prefs_url=prefs_url))}</a></div>"
        )

    html_body = f"""<!doctype html>
<html lang="{code}">
  <body style="margin:0;padding:0;background-color:#F2FAF8;color:#12232B;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#F2FAF8;padding:28px 16px;">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="max-width:540px;background-color:#FFFFFF;border:1px solid #D5ECE6;border-radius:12px;overflow:hidden;">
            <tr>
              <td style="background-color:#2FB5A3;padding:18px 24px;color:#FFFFFF;">
                <div style="font-size:21px;font-weight:700;">{safe_app}</div>
                <div style="font-size:12px;color:#E8FAF6;">{safe_powered}</div>
              </td>
            </tr>
            <tr>
              <td style="padding:24px;">
                <p style="margin:0 0 8px 0;font-size:14px;color:#3B545E;">{safe_greeting}</p>
                <p style="margin:0 0 14px 0;font-size:18px;font-weight:700;color:#12232B;">{safe_heading}</p>
                {paras_html}
                {box_html}
                {details_html}
                {cta_html}
                <div style="border-top:1px solid #E2F1ED;padding-top:14px;font-size:12px;color:#55707A;">
                  {html.escape(s["footer_help"].format(support=support)).replace(safe_support, f'<a href="mailto:{safe_support}" style="color:#2FB5A3;text-decoration:none;font-weight:600;">{safe_support}</a>')}
                  {prefs_html}
                </div>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""
    return text_body, html_body


def enqueue_welcome_email(
    db: Session,
    *,
    user_id: str,
    to_address: str,
    name: str,
    language: str = "en",
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    code = _norm_lang(language)
    s = _strings(code)
    text_body, html_body = render_matsya_branded_email(
        lang=code,
        heading=s["welcome_heading"].format(name=(name or "there").strip() or "there"),
        greeting_name=name,
        body_paragraphs=[s["welcome_body"]],
        cta_label=s["welcome_cta"],
        cta_url=f"{get_public_base_url()}/dashboard",
        include_prefs_link=True,
    )
    return enqueue_email(
        db,
        category=EmailCategory.TRANSACTIONAL,
        to_address=to_address,
        subject=s["welcome_subject"],
        text_body=text_body,
        html_body=html_body,
        language=code,
        user_id=user_id,
        idempotency_key=f"welcome:{user_id}",
        priority=35,
        metadata={"event": "welcome"},
        background_tasks=background_tasks,
        commit=commit,
    )


def enqueue_new_signin_alert(
    db: Session,
    *,
    user_id: str,
    to_address: str,
    name: str,
    language: str,
    browser_name: str,
    os_name: str,
    approx_location: str,
    signed_in_at: datetime | None = None,
    session_id: str | None = None,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    from app.services.health_monitor import is_synthetic_monitor_email

    if is_synthetic_monitor_email(to_address):
        return None
    code = _norm_lang(language)
    s = _strings(code)
    time_ist = format_ist_time(signed_in_at)
    reset_url = f"{get_public_base_url()}/login?reset=1"
    text_body, html_body = render_matsya_branded_email(
        lang=code,
        heading=s["signin_heading"],
        greeting_name=name,
        body_paragraphs=[s["signin_body"]],
        details=[
            (s["signin_time"], time_ist),
            (s["signin_place"], approx_location or "Unknown city"),
            (s["signin_browser"], browser_name),
            (s["signin_os"], os_name),
        ],
        cta_label=s["signin_not_you"],
        cta_url=reset_url,
    )
    return enqueue_email(
        db,
        category=EmailCategory.SECURITY,
        to_address=to_address,
        subject=s["signin_subject"],
        text_body=text_body,
        html_body=html_body,
        language=code,
        user_id=user_id,
        idempotency_key=f"new-signin:{session_id}" if session_id else None,
        priority=10,
        metadata={"event": "new_signin", "browser": browser_name, "os": os_name, "place": approx_location},
        background_tasks=background_tasks,
        commit=commit,
    )


def enqueue_password_changed_email(
    db: Session,
    *,
    user_id: str,
    to_address: str,
    name: str,
    language: str = "en",
    changed_at: datetime | None = None,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    code = _norm_lang(language)
    s = _strings(code)
    time_ist = format_ist_time(changed_at)
    text_body, html_body = render_matsya_branded_email(
        lang=code,
        heading=s["pwd_heading"],
        greeting_name=name,
        body_paragraphs=[s["pwd_body"].format(time_ist=time_ist, support=get_support_email())],
        cta_label=s["signin_not_you"],
        cta_url=f"{get_public_base_url()}/login?reset=1",
    )
    return enqueue_email(
        db,
        category=EmailCategory.SECURITY,
        to_address=to_address,
        subject=s["pwd_subject"],
        text_body=text_body,
        html_body=html_body,
        language=code,
        user_id=user_id,
        priority=10,
        metadata={"event": "password_changed"},
        background_tasks=background_tasks,
        commit=commit,
    )


def enqueue_location_shared_receipt(
    db: Session,
    *,
    user_id: str,
    to_address: str,
    name: str,
    language: str,
    lat: float,
    lon: float,
    accuracy_m: float | None = None,
    shared_at: datetime | None = None,
    session_id: str | None = None,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    code = _norm_lang(language)
    s = _strings(code)
    coords = f"{lat:.6f}, {lon:.6f}"
    acc_text = f"±{round(accuracy_m)} m" if accuracy_m is not None else "Not reported"
    time_ist = format_ist_time(shared_at)
    maps_url = f"https://www.google.com/maps?q={lat:.6f},{lon:.6f}"
    text_body, html_body = render_matsya_branded_email(
        lang=code,
        heading=s["loc_heading"],
        greeting_name=name,
        body_paragraphs=[s["loc_body"]],
        details=[
            (s["loc_coords"], coords),
            (s["loc_accuracy"], acc_text),
            (s["loc_time"], time_ist),
        ],
        cta_label=s["loc_maps"],
        cta_url=maps_url,
    )
    return enqueue_email(
        db,
        category=EmailCategory.TRANSACTIONAL,
        to_address=to_address,
        subject=s["loc_subject"],
        text_body=text_body,
        html_body=html_body,
        language=code,
        user_id=user_id,
        idempotency_key=f"location-shared:{session_id}" if session_id else None,
        priority=25,
        metadata={"event": "location_shared", "lat": round(lat, 6), "lon": round(lon, 6)},
        background_tasks=background_tasks,
        commit=commit,
    )


def enqueue_sos_recorded_receipt(
    db: Session,
    *,
    user_id: str,
    to_address: str,
    name: str,
    language: str,
    sos_id: str,
    lat: float,
    lon: float,
    recorded_at: datetime | None = None,
    assigned_mrcc: str | None = None,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    code = _norm_lang(language)
    s = _strings(code)
    coords = f"{lat:.6f}, {lon:.6f}"
    time_ist = format_ist_time(recorded_at)
    maps_url = f"https://www.google.com/maps?q={lat:.6f},{lon:.6f}"
    details = [
        ("SOS ID", sos_id),
        (s["loc_coords"], coords),
        (s["loc_time"], time_ist),
    ]
    if assigned_mrcc:
        details.append(("MRCC", assigned_mrcc))
    text_body, html_body = render_matsya_branded_email(
        lang=code,
        heading=s["sos_heading"],
        greeting_name=name,
        body_paragraphs=[s["sos_body"].format(sos_id=sos_id)],
        highlight_box=s["sos_call_reminder"],
        details=details,
        cta_label=s["loc_maps"],
        cta_url=maps_url,
    )
    return enqueue_email(
        db,
        category=EmailCategory.SECURITY,
        to_address=to_address,
        subject=s["sos_subject"].format(sos_id=sos_id),
        text_body=text_body,
        html_body=html_body,
        language=code,
        user_id=user_id,
        idempotency_key=f"sos-receipt:{sos_id}",
        priority=1,
        bypass_rate_limit=True,
        metadata={"event": "sos_recorded", "sos_id": sos_id},
        background_tasks=background_tasks,
        commit=commit,
    )


def enqueue_feedback_received_email(
    db: Session,
    *,
    to_address: str,
    name: str | None,
    language: str,
    rating: int,
    feedback_id: str,
    user_id: str | None = None,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    code = _norm_lang(language)
    s = _strings(code)
    text_body, html_body = render_matsya_branded_email(
        lang=code,
        heading=s["fb_heading"],
        greeting_name=name or "there",
        body_paragraphs=[s["fb_body"].format(rating=rating)],
    )
    return enqueue_email(
        db,
        category=EmailCategory.TRANSACTIONAL,
        to_address=to_address,
        subject=s["fb_subject"],
        text_body=text_body,
        html_body=html_body,
        language=code,
        user_id=user_id,
        idempotency_key=f"feedback-receipt:{feedback_id}",
        priority=40,
        metadata={"event": "feedback_received", "feedback_id": feedback_id},
        background_tasks=background_tasks,
        commit=commit,
    )


def enqueue_account_export_email(
    db: Session,
    *,
    user_id: str,
    to_address: str,
    name: str,
    language: str = "en",
    exported_at: datetime | None = None,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    code = _norm_lang(language)
    s = _strings(code)
    time_ist = format_ist_time(exported_at)
    text_body, html_body = render_matsya_branded_email(
        lang=code,
        heading=s["export_heading"],
        greeting_name=name,
        body_paragraphs=[s["export_body"].format(time_ist=time_ist, support=get_support_email())],
    )
    return enqueue_email(
        db,
        category=EmailCategory.SECURITY,
        to_address=to_address,
        subject=s["export_subject"],
        text_body=text_body,
        html_body=html_body,
        language=code,
        user_id=user_id,
        priority=15,
        metadata={"event": "account_export"},
        background_tasks=background_tasks,
        commit=commit,
    )


def enqueue_account_deleted_email(
    db: Session,
    *,
    user_id: str,
    to_address: str,
    name: str,
    language: str = "en",
    deleted_at: datetime | None = None,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    code = _norm_lang(language)
    s = _strings(code)
    time_ist = format_ist_time(deleted_at)
    text_body, html_body = render_matsya_branded_email(
        lang=code,
        heading=s["delete_heading"],
        greeting_name=name,
        body_paragraphs=[s["delete_body"].format(time_ist=time_ist, support=get_support_email())],
    )
    return enqueue_email(
        db,
        category=EmailCategory.SECURITY,
        to_address=to_address,
        subject=s["delete_subject"],
        text_body=text_body,
        html_body=html_body,
        language=code,
        user_id=user_id,
        idempotency_key=f"account-deleted:{user_id}",
        priority=10,
        metadata={"event": "account_deleted"},
        background_tasks=background_tasks,
        commit=commit,
    )


def enqueue_chat_misuse_warning_email(
    db: Session,
    *,
    user_id: str,
    to_address: str,
    name: str,
    language: str,
    flag_count: int,
    window_key: str,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    code = _norm_lang(language)
    s = _strings(code)
    support = get_support_email()
    terms_url = f"{get_public_base_url()}/terms"
    text_body, html_body = render_matsya_branded_email(
        lang=code,
        heading=s["misuse_heading"],
        greeting_name=name,
        body_paragraphs=[
            s["misuse_body"].format(count=flag_count),
            s["misuse_appeal"].format(support=support),
        ],
        cta_label=s["misuse_terms"],
        cta_url=terms_url,
    )
    return enqueue_email(
        db,
        category=EmailCategory.SECURITY,
        to_address=to_address,
        subject=s["misuse_subject"],
        text_body=text_body,
        html_body=html_body,
        language=code,
        user_id=user_id,
        idempotency_key=f"chat-misuse-warning:{user_id}:{window_key}",
        priority=15,
        metadata={"event": "chat_misuse_warning", "flag_count": flag_count},
        background_tasks=background_tasks,
        commit=commit,
    )
