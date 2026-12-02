import type { LangCode } from "./i18n";
import { getAssistantPersona } from "@/lib/brand";

export const TOUR_STORAGE_KEY = "matsya.guided_tour.completed.v1";
export const TOUR_REPLAY_FLAG_KEY = "matsya.guided_tour.replay_pending";
export const TOUR_REPLAY_EVENT = "matsya:replay-tour";

export type TourStepId =
  | "nav-dashboard"
  | "nav-map"
  | "nav-assistant"
  | "nav-alerts"
  | "nav-services"
  | "nav-language"
  | "nav-appearance"
  | "nav-faq"
  | "nav-feedback"
  | "nav-settings";

export interface TourStepCopy {
  title: string;
  description: string;
}

export interface TourCopy {
  next: string;
  previous: string;
  done: string;
  skip: string;
  progressTemplate: string;
  settingsSectionTitle: string;
  settingsSectionDesc: string;
  replayButton: string;
  steps: Record<TourStepId, TourStepCopy>;
}

export function isTourCompleted(): boolean {
  try {
    return typeof localStorage !== "undefined" && localStorage.getItem(TOUR_STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}

export function markTourCompleted(): void {
  try {
    if (typeof localStorage !== "undefined") {
      localStorage.setItem(TOUR_STORAGE_KEY, "1");
    }
    if (typeof sessionStorage !== "undefined") {
      sessionStorage.removeItem(TOUR_REPLAY_FLAG_KEY);
    }
  } catch {
    /* ignore storage failures */
  }
}

export function clearTourCompletion(): void {
  try {
    if (typeof localStorage !== "undefined") {
      localStorage.removeItem(TOUR_STORAGE_KEY);
    }
  } catch {
    /* ignore storage failures */
  }
}

export function scheduleTourReplay(): void {
  clearTourCompletion();
  try {
    if (typeof sessionStorage !== "undefined") {
      sessionStorage.setItem(TOUR_REPLAY_FLAG_KEY, "1");
    }
  } catch {
    /* ignore */
  }
}

export function requestTourReplay(): void {
  scheduleTourReplay();
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent(TOUR_REPLAY_EVENT));
  }
}

export function consumeTourReplayFlag(): boolean {
  try {
    if (typeof sessionStorage === "undefined") return false;
    const pending = sessionStorage.getItem(TOUR_REPLAY_FLAG_KEY) === "1";
    if (pending) sessionStorage.removeItem(TOUR_REPLAY_FLAG_KEY);
    return pending;
  } catch {
    return false;
  }
}

export const tourCopy: Record<LangCode, TourCopy> = {
  en: {
    next: "Next",
    previous: "Back",
    done: "Done",
    skip: "Skip",
    progressTemplate: "{{current}} of {{total}}",
    settingsSectionTitle: "Guided tour",
    settingsSectionDesc: "Walk through Matsya's main icons and features step by step.",
    replayButton: "Replay tour",
    steps: {
      "nav-dashboard": {
        title: "Dashboard",
        description: "See your clear safety verdict — safe, caution, or unsafe — with waves, wind, and tide.",
      },
      "nav-map": {
        title: "Coastal Map",
        description: "Inspect weather zones, fishing zones (PFZ), maritime boundaries, and live boat position.",
      },
      "nav-assistant": {
        title: "Sagar Mitra Assistant",
        description: "Ask questions by voice or text in your language and inspect the sources behind every reply.",
      },
      "nav-alerts": {
        title: "Coastal Alerts",
        description: "Check active weather advisories, sea-state warnings, and boundary notices for your area.",
      },
      "nav-services": {
        title: "Services & SOS",
        description: "Share your exact GPS fix, start live sharing, or record an SOS with emergency numbers.",
      },
      "nav-language": {
        title: "Language",
        description: "Switch Matsya between English and 10 Indian languages at any time.",
      },
      "nav-appearance": {
        title: "Theme & Text size",
        description: "Adjust light or dark mode and text size for easier reading in bright sunlight.",
      },
      "nav-faq": {
        title: "FAQ",
        description: "Read quick answers about data sources, supported languages, location privacy, and SOS.",
      },
      "nav-feedback": {
        title: "Feedback",
        description: "Rate Matsya and send suggestions or issues directly to our support team.",
      },
      "nav-settings": {
        title: "Settings",
        description: "Pick your vessel profile, manage signed-in devices, or replay this tour anytime.",
      },
    },
  },
  hi: {
    next: "आगे",
    previous: "पीछे",
    done: "समाप्त",
    skip: "छोड़ें",
    progressTemplate: "{{current}} / {{total}}",
    settingsSectionTitle: "गाइडेड टूर",
    settingsSectionDesc: "मत्स्य के मुख्य आइकन और सुविधाओं को चरण-दर-चरण जानें।",
    replayButton: "टूर फिर से चलाएँ",
    steps: {
      "nav-dashboard": {
        title: "डैशबोर्ड",
        description: "लहरों, हवा और ज्वार के साथ स्पष्ट सुरक्षा स्थिति — सुरक्षित, सावधानी या असुरक्षित — देखें।",
      },
      "nav-map": {
        title: "तटीय नक्शा",
        description: "मौसम क्षेत्र, मछली पकड़ने के क्षेत्र (PFZ), समुद्री सीमाएँ और लाइव स्थान देखें।",
      },
      "nav-assistant": {
        title: "सागर मित्र सहायक",
        description: "अपनी भाषा में आवाज़ या पाठ से पूछें और हर उत्तर का स्रोत देखें।",
      },
      "nav-alerts": {
        title: "चेतावनियाँ",
        description: "अपने क्षेत्र के मौसम परामर्श और समुद्री चेतावनियाँ जांचें।",
      },
      "nav-services": {
        title: "सेवाएँ और SOS",
        description: "सटीक GPS स्थान साझा करें, लाइव शेयरिंग शुरू करें या SOS दर्ज करें।",
      },
      "nav-language": {
        title: "भाषा",
        description: "कभी भी अंग्रेज़ी और 10 भारतीय भाषाओं के बीच बदलें।",
      },
      "nav-appearance": {
        title: "थीम और अक्षर आकार",
        description: "तेज़ धूप में आसानी से पढ़ने के लिए लाइट/डार्क मोड और अक्षर आकार बदलें।",
      },
      "nav-faq": {
        title: "सवाल-जवाब",
        description: "डेटा स्रोतों, भाषाओं, स्थान और SOS के बारे में त्वरित उत्तर पढ़ें।",
      },
      "nav-feedback": {
        title: "फ़ीडबैक",
        description: "मत्स्य को रेट करें और सुझाव या समस्या हमारी सपोर्ट टीम को भेजें।",
      },
      "nav-settings": {
        title: "सेटिंग्स",
        description: "नाव प्रोफ़ाइल चुनें, डिवाइस प्रबंधित करें या इस टूर को दोबारा देखें।",
      },
    },
  },
  gu: {
    next: "આગળ",
    previous: "પાછળ",
    done: "પૂર્ણ",
    skip: "છોડો",
    progressTemplate: "{{current}} / {{total}}",
    settingsSectionTitle: "માર્ગદર્શિત પ્રવાસ",
    settingsSectionDesc: "મત્સ્યના મુખ્ય આઇકન અને સુવિધાઓ પગલું-દર-પગલું સમજો.",
    replayButton: "ટૂર ફરી ચલાવો",
    steps: {
      "nav-dashboard": {
        title: "ડેશબોર્ડ",
        description: "મોજાં, પવન અને ભરતી સાથે સ્પષ્ટ સલામતી સ્થિતિ — સુરક્ષિત, સાવધાની કે અસુરક્ષિત — જુઓ.",
      },
      "nav-map": {
        title: "તટીય નકશો",
        description: "હવામાન વિસ્તારો, PFZ માછીમારી ક્ષેત્રો, દરિયાઈ સીમાઓ અને લાઇવ સ્થાન જુઓ.",
      },
      "nav-assistant": {
        title: "નાખુદા સહાયક",
        description: "તમારી ભાષામાં બોલીને કે લખીને પૂછો અને દરેક જવાબનો સ્રોત જુઓ.",
      },
      "nav-alerts": {
        title: "ચેતવણીઓ",
        description: "તમારા વિસ્તાર માટેની હવામાન સૂચનાઓ અને દરિયાઈ ચેતવણીઓ તપાસો.",
      },
      "nav-services": {
        title: "સેવાઓ અને SOS",
        description: "ચોક્કસ GPS સ્થાન શેર કરો, લાઇવ શેરિંગ શરૂ કરો અથવા SOS નોંધો.",
      },
      "nav-language": {
        title: "ભાષા",
        description: "કોઈપણ સમયે અંગ્રેજી અને 10 ભારતીય ભાષાઓ વચ્ચે બદલો.",
      },
      "nav-appearance": {
        title: "થીમ અને લખાણનું કદ",
        description: "તડકામાં સરળતાથી વાંચવા માટે લાઇટ/ડાર્ક મોડ અને લખાણનું કદ ગોઠવો.",
      },
      "nav-faq": {
        title: "પ્રશ્નોત્તરી",
        description: "ડેટા સ્રોતો, ભાષાઓ, સ્થાન અને SOS વિશે ઝડપી જવાબો વાંચો.",
      },
      "nav-feedback": {
        title: "પ્રતિસાદ",
        description: "મત્સ્યને રેટ કરો અને સૂચન કે સમસ્યા અમારી સપોર્ટ ટીમને મોકલો.",
      },
      "nav-settings": {
        title: "સેટિંગ્સ",
        description: "બોટ પ્રોફાઇલ પસંદ કરો, ડિવાઇસ મેનેજ કરો અથવા આ ટૂર ફરી જુઓ.",
      },
    },
  },
  mr: {
    next: "पुढे",
    previous: "मागे",
    done: "पूर्ण",
    skip: "वगळा",
    progressTemplate: "{{current}} / {{total}}",
    settingsSectionTitle: "मार्गदर्शित टूर",
    settingsSectionDesc: "मत्स्यमधील मुख्य चिन्हे आणि सुविधा टप्प्याटप्प्याने पहा.",
    replayButton: "टूर पुन्हा सुरू करा",
    steps: {
      "nav-dashboard": {
        title: "डॅशबोर्ड",
        description: "लाटा, वारा आणि भरतीसह स्पष्ट सुरक्षितता स्थिती — सुरक्षित, सावधगिरी किंवा असुरक्षित — पहा.",
      },
      "nav-map": {
        title: "किनारी नकाशा",
        description: "हवामान क्षेत्रे, PFZ मासेमारी क्षेत्रे, सागरी सीमा आणि थेट स्थान पहा.",
      },
      "nav-assistant": {
        title: "दर्यासारंग सहाय्यक",
        description: "तुमच्या भाषेत बोलून किंवा लिहून विचारा आणि प्रत्येक उत्तराचा स्रोत पहा.",
      },
      "nav-alerts": {
        title: "इशारे",
        description: "तुमच्या भागातील हवामान सल्ले आणि सागरी इशारे तपासा.",
      },
      "nav-services": {
        title: "सेवा आणि SOS",
        description: "अचूक GPS स्थान शेअर करा, थेट शेअरिंग सुरू करा किंवा SOS नोंदवा.",
      },
      "nav-language": {
        title: "भाषा",
        description: "कधीही इंग्रजी आणि 10 भारतीय भाषांमध्ये बदला.",
      },
      "nav-appearance": {
        title: "थीम आणि अक्षर आकार",
        description: "उन्हात सहज वाचण्यासाठी लाइट/डार्क मोड आणि अक्षरांचा आकार बदला.",
      },
      "nav-faq": {
        title: "प्रश्नोत्तरे",
        description: "डेटा स्रोत, भाषा, स्थान आणि SOS बद्दल झटपट उत्तरे वाचा.",
      },
      "nav-feedback": {
        title: "अभिप्राय",
        description: "मत्स्यला रेट करा आणि सूचना किंवा अडचण सपोर्ट टीमला पाठवा.",
      },
      "nav-settings": {
        title: "सेटिंग्ज",
        description: "बोट प्रोफाइल निवडा, डिव्हाइस व्यवस्थापित करा किंवा हा टूर पुन्हा पहा.",
      },
    },
  },
  ta: {
    next: "அடுத்து",
    previous: "முன்",
    done: "முடிந்தது",
    skip: "தவிர்",
    progressTemplate: "{{current}} / {{total}}",
    settingsSectionTitle: "வழிகாட்டி சுற்றுலா",
    settingsSectionDesc: "மத்ஸ்யாவின் முக்கிய சின்னங்கள் மற்றும் அம்சங்களைப் படிப்படியாக அறிந்துகொள்ளுங்கள்.",
    replayButton: "சுற்றுலாவை மீண்டும் தொடங்கு",
    steps: {
      "nav-dashboard": {
        title: "முகப்புப் பலகை",
        description: "அலைகள், காற்று மற்றும் அலையோட்டத்துடன் பாதுகாப்பானது, எச்சரிக்கை அல்லது பாதுகாப்பற்றது என்பதை உடனே காண்க.",
      },
      "nav-map": {
        title: "கடற்கரை வரைபடம்",
        description: "வானிலை பகுதிகள், மீன்பிடி பகுதிகள் (PFZ), கடல் எல்லைகள் மற்றும் நேரடி இருப்பிடத்தைப் பார்க்கவும்.",
      },
      "nav-assistant": {
        title: "கடல் துணை உதவியாளர்",
        description: "உங்கள் மொழியில் பேசி அல்லது தட்டச்சு செய்து கேளுங்கள்; ஒவ்வொரு பதிலின் மூலத்தையும் காண்க.",
      },
      "nav-alerts": {
        title: "எச்சரிக்கைகள்",
        description: "உங்கள் பகுதிக்கான வானிலை ஆலோசனைகள் மற்றும் கடல் எச்சரிக்கைகளைப் பார்க்கவும்.",
      },
      "nav-services": {
        title: "சேவைகள் & SOS",
        description: "துல்லியமான GPS இருப்பிடத்தைப் பகிருங்கள், நேரடி பகிர்வைத் தொடங்குங்கள் அல்லது SOS பதிவு செய்யுங்கள்.",
      },
      "nav-language": {
        title: "மொழி",
        description: "ஆங்கிலம் மற்றும் 10 இந்திய மொழிகளுக்கு இடையே எப்போது வேண்டுமானாலும் மாறவும்.",
      },
      "nav-appearance": {
        title: "தீம் & எழுத்து அளவு",
        description: "வெயிலில் எளிதாகப் படிக்க ஒளி/இருள் பயன்முறை மற்றும் எழுத்து அளவை அமைக்கவும்.",
      },
      "nav-faq": {
        title: "கேள்விகள்",
        description: "தரவு மூலங்கள், மொழிகள், இருப்பிடம் மற்றும் SOS குறித்த விரைவான பதில்களைப் படிக்கவும்.",
      },
      "nav-feedback": {
        title: "கருத்து",
        description: "மத்ஸ்யாவை மதிப்பிட்டு உங்கள் ஆலோசனைகளை ஆதரவுக் குழுவுக்கு அனுப்புங்கள்.",
      },
      "nav-settings": {
        title: "அமைப்புகள்",
        description: "படகு வகையைத் தேர்ந்தெடுக்கவும், சாதனங்களை நிர்வகிக்கவும் அல்லது சுற்றுலாவை மீண்டும் இயக்கவும்.",
      },
    },
  },
  te: {
    next: "తర్వాత",
    previous: "వెనుకకు",
    done: "పూర్తయింది",
    skip: "దాటవేయి",
    progressTemplate: "{{current}} / {{total}}",
    settingsSectionTitle: "మార్గదర్శక పర్యటన",
    settingsSectionDesc: "మత్స్య ప్రధాన ఐకాన్లు మరియు ఫీచర్లను దశలవారీగా తెలుసుకోండి.",
    replayButton: "టూర్ మళ్ళీ చూడండి",
    steps: {
      "nav-dashboard": {
        title: "డ్యాష్‌బోర్డ్",
        description: "అలలు, గాలి, పోటుపాటుతో సురక్షితం, జాగ్రత్త లేదా అసురక్షితం అనే స్పష్టమైన స్థితిని చూడండి.",
      },
      "nav-map": {
        title: "తీరప్రాంత మ్యాప్",
        description: "వాతావరణ జోన్లు, చేపల వేట జోన్లు (PFZ), సముద్ర సరిహద్దులు మరియు లైవ్ స్థానాన్ని చూడండి.",
      },
      "nav-assistant": {
        title: "Sagar Mitra సహాయకుడు",
        description: "మీ భాషలో వాయిస్ లేదా టెక్స్ట్‌తో అడగండి మరియు ప్రతి సమాధానం మూలాన్ని చూడండి.",
      },
      "nav-alerts": {
        title: "హెచ్చరికలు",
        description: "మీ ప్రాంతపు వాతావరణ సలహాలు మరియు సముద్ర హెచ్చరికలను తనిఖీ చేయండి.",
      },
      "nav-services": {
        title: "సేవలు & SOS",
        description: "ఖచ్చితమైన GPS స్థానాన్ని షేర్ చేయండి, లైవ్ షేరింగ్ ప్రారంభించండి లేదా SOS నమోదు చేయండి.",
      },
      "nav-language": {
        title: "భాష",
        description: "ఇంగ్లీష్ మరియు 10 భారతీయ భాషల మధ్య ఎప్పుడైనా మారండి.",
      },
      "nav-appearance": {
        title: "థీమ్ & అక్షర పరిమాణం",
        description: "ఎండలో సులభంగా చదవడానికి లైట్/డార్క్ మోడ్ మరియు అక్షర పరిమాణాన్ని మార్చండి.",
      },
      "nav-faq": {
        title: "ప్రశ్నలు",
        description: "డేటా మూలాలు, భాషలు, స్థానం మరియు SOS పై త్వరిత సమాధానాలు చదవండి.",
      },
      "nav-feedback": {
        title: "అభిప్రాయం",
        description: "మత్స్యకు రేటింగ్ ఇచ్చి సూచనలు లేదా సమస్యలను సపోర్ట్‌కు పంపండి.",
      },
      "nav-settings": {
        title: "సెట్టింగ్స్",
        description: "పడవ రకాన్ని ఎంచుకోండి, పరికరాలను నిర్వహించండి లేదా ఈ టూర్ మళ్ళీ చూడండి.",
      },
    },
  },
  ml: {
    next: "അടുത്തത്",
    previous: "പിന്നിലേക്ക്",
    done: "പൂർത്തിയായി",
    skip: "ഒഴിവാക്കുക",
    progressTemplate: "{{current}} / {{total}}",
    settingsSectionTitle: "വഴികാട്ടി ടൂർ",
    settingsSectionDesc: "മത്സ്യയിലെ പ്രധാന ഐക്കണുകളും സവിശേഷതകളും ഘട്ടംഘട്ടമായി മനസ്സിലാക്കുക.",
    replayButton: "ടൂർ വീണ്ടും കാണുക",
    steps: {
      "nav-dashboard": {
        title: "ഡാഷ്ബോർഡ്",
        description: "തിരമാല, കാറ്റ്, വേലിയേറ്റം എന്നിവ സഹിതം സുരക്ഷിതം, ജാഗ്രത അല്ലെങ്കിൽ അസുരക്ഷിതം എന്ന വ്യക്തമായ നില കാണുക.",
      },
      "nav-map": {
        title: "തീരദേശ മാപ്പ്",
        description: "കാലാവസ്ഥാ മേഖലകൾ, PFZ മത്സ്യബന്ധന മേഖലകൾ, സമുദ്ര അതിർത്തികൾ, ലൈവ് ലൊക്കേഷൻ എന്നിവ കാണുക.",
      },
      "nav-assistant": {
        title: "കപ്പിത്താൻ സഹായി",
        description: "നിങ്ങളുടെ ഭാഷയിൽ സംസാരിച്ചോ എഴുതിയോ ചോദിക്കൂ, ഓരോ മറുപടിയുടെയും ഉറവിടം കാണുക.",
      },
      "nav-alerts": {
        title: "മുന്നറിയിപ്പുകൾ",
        description: "നിങ്ങളുടെ പ്രദേശത്തെ കാലാവസ്ഥാ ഉപദേശങ്ങളും കടൽ മുന്നറിയിപ്പുകളും പരിശോധിക്കുക.",
      },
      "nav-services": {
        title: "സേവനങ്ങളും SOS-ഉം",
        description: "കൃത്യമായ GPS സ്ഥാനം പങ്കിടുക, ലൈവ് പങ്കിടൽ ആരംഭിക്കുക അല്ലെങ്കിൽ SOS രേഖപ്പെടുത്തുക.",
      },
      "nav-language": {
        title: "ഭാഷ",
        description: "ഇംഗ്ലീഷും 10 ഇന്ത്യൻ ഭാഷകളും തമ്മിൽ എപ്പോൾ വേണമെങ്കിലും മാറുക.",
      },
      "nav-appearance": {
        title: "തീം & അക്ഷര വലുപ്പം",
        description: "വെയിലത്ത് എളുപ്പത്തിൽ വായിക്കാൻ ലൈറ്റ്/ഡാർക്ക് മോഡും അക്ഷര വലുപ്പവും ക്രമീകരിക്കുക.",
      },
      "nav-faq": {
        title: "ചോദ്യങ്ങൾ",
        description: "ഡാറ്റാ ഉറവിടങ്ങൾ, ഭാഷകൾ, ലൊക്കേഷൻ, SOS എന്നിവയെക്കുറിച്ചുള്ള വേഗത്തിലുള്ള ഉത്തരങ്ങൾ വായിക്കുക.",
      },
      "nav-feedback": {
        title: "അഭിപ്രായം",
        description: "മത്സ്യയെ റേറ്റ് ചെയ്ത് നിർദ്ദേശങ്ങളോ പ്രശ്നങ്ങളോ സപ്പോർട്ട് ടീമിന് അയയ്ക്കുക.",
      },
      "nav-settings": {
        title: "ക്രമീകരണങ്ങൾ",
        description: "ബോട്ട് പ്രൊഫൈൽ തിരഞ്ഞെടുക്കുക, ഉപകരണങ്ങൾ നിയന്ത്രിക്കുക അല്ലെങ്കിൽ ഈ ടൂർ വീണ്ടും കാണുക.",
      },
    },
  },
  bn: {
    next: "পরবর্তী",
    previous: "পেছনে",
    done: "সম্পন্ন",
    skip: "এড়িয়ে যান",
    progressTemplate: "{{current}} / {{total}}",
    settingsSectionTitle: "গাইডেড ট্যুর",
    settingsSectionDesc: "মৎস্য-এর মূল আইকন ও ফিচারগুলো ধাপে ধাপে দেখে নিন।",
    replayButton: "ট্যুর আবার দেখুন",
    steps: {
      "nav-dashboard": {
        title: "ড্যাশবোর্ড",
        description: "ঢেউ, বাতাস ও জোয়ারসহ নিরাপদ, সতর্কতা বা অনিরাপদ — স্পষ্ট নিরাপত্তার অবস্থা দেখুন।",
      },
      "nav-map": {
        title: "উপকূলীয় মানচিত্র",
        description: "আবহাওয়া অঞ্চল, মাছ ধরার এলাকা (PFZ), সামুদ্রিক সীমানা ও লাইভ অবস্থান দেখুন।",
      },
      "nav-assistant": {
        title: "মাঝি সহায়ক",
        description: "নিজের ভাষায় কথা বলে বা লিখে প্রশ্ন করুন এবং প্রতিটি উত্তরের উৎস দেখুন।",
      },
      "nav-alerts": {
        title: "সতর্কতা",
        description: "আপনার এলাকার আবহাওয়া পরামর্শ ও সামুদ্রিক সতর্কতাগুলো দেখুন।",
      },
      "nav-services": {
        title: "পরিষেবা ও SOS",
        description: "সঠিক GPS অবস্থান শেয়ার করুন, লাইভ শেয়ারিং চালু করুন বা SOS নথিভুক্ত করুন।",
      },
      "nav-language": {
        title: "ভাষা",
        description: "যেকোনো সময় ইংরেজি ও ১০টি ভারতীয় ভাষার মধ্যে পরিবর্তন করুন।",
      },
      "nav-appearance": {
        title: "থিম ও লেখার আকার",
        description: "রোদে সহজে পড়ার জন্য লাইট/ডার্ক মোড ও লেখার আকার সামঞ্জস্য করুন।",
      },
      "nav-faq": {
        title: "প্রশ্নোত্তর",
        description: "তথ্যের উৎস, ভাষা, অবস্থান ও SOS সম্পর্কে দ্রুত উত্তর পড়ুন।",
      },
      "nav-feedback": {
        title: "মতামত",
        description: "মৎস্য-কে রেট দিন এবং পরামর্শ বা সমস্যা আমাদের সাপোর্ট টিমে পাঠান।",
      },
      "nav-settings": {
        title: "সেটিংস",
        description: "নৌকার ধরন বেছে নিন, ডিভাইস পরিচালনা করুন বা এই ট্যুর আবার দেখুন।",
      },
    },
  },
  kn: {
    next: "ಮುಂದೆ",
    previous: "ಹಿಂದೆ",
    done: "ಮುಗಿಯಿತು",
    skip: "ಬಿಟ್ಟುಬಿಡಿ",
    progressTemplate: "{{current}} / {{total}}",
    settingsSectionTitle: "ಮಾರ್ಗದರ್ಶಿ ಪ್ರವಾಸ",
    settingsSectionDesc: "ಮತ್ಸ್ಯದ ಪ್ರಮುಖ ಐಕಾನ್‌ಗಳು ಮತ್ತು ವೈಶಿಷ್ಟ್ಯಗಳನ್ನು ಹಂತ ಹಂತವಾಗಿ ತಿಳಿಯಿರಿ.",
    replayButton: "ಟೂರ್ ಮತ್ತೆ ನೋಡಿ",
    steps: {
      "nav-dashboard": {
        title: "ಡ್ಯಾಶ್‌ಬೋರ್ಡ್",
        description: "ಅಲೆಗಳು, ಗಾಳಿ ಮತ್ತು ಉಬ್ಬರವಿಳಿತದೊಂದಿಗೆ ಸುರಕ್ಷಿತ, ಎಚ್ಚರಿಕೆ ಅಥವಾ ಅಸುರಕ್ಷಿತ ಸ್ಥಿತಿಯನ್ನು ನೋಡಿ.",
      },
      "nav-map": {
        title: "ಕರಾವಳಿ ನಕ್ಷೆ",
        description: "ಹವಾಮಾನ ವಲಯಗಳು, ಮೀನುಗಾರಿಕೆ ವಲಯಗಳು (PFZ), ಸಮುದ್ರ ಗಡಿಗಳು ಮತ್ತು ಲೈವ್ ಸ್ಥಳವನ್ನು ನೋಡಿ.",
      },
      "nav-assistant": {
        title: "ಅಂಬಿಗ ಸಹಾಯಕ",
        description: "ನಿಮ್ಮ ಭಾಷೆಯಲ್ಲಿ ಧ್ವನಿ ಅಥವಾ ಪಠ್ಯದ ಮೂಲಕ ಕೇಳಿ ಮತ್ತು ಪ್ರತಿ ಉತ್ತರದ ಮೂಲವನ್ನು ನೋಡಿ.",
      },
      "nav-alerts": {
        title: "ಎಚ್ಚರಿಕೆಗಳು",
        description: "ನಿಮ್ಮ ಪ್ರದೇಶದ ಹವಾಮಾನ ಸಲಹೆಗಳು ಮತ್ತು ಸಮುದ್ರ ಎಚ್ಚರಿಕೆಗಳನ್ನು ಪರಿಶೀಲಿಸಿ.",
      },
      "nav-services": {
        title: "ಸೇವೆಗಳು & SOS",
        description: "ನಿಖರವಾದ GPS ಸ್ಥಳ ಹಂಚಿಕೊಳ್ಳಿ, ಲೈವ್ ಹಂಚಿಕೆ ಪ್ರಾರಂಭಿಸಿ ಅಥವಾ SOS ದಾಖಲಿಸಿ.",
      },
      "nav-language": {
        title: "ಭಾಷೆ",
        description: "ಇಂಗ್ಲಿಷ್ ಮತ್ತು 10 ಭಾರತೀಯ ಭಾಷೆಗಳ ನಡುವೆ ಯಾವಾಗ ಬೇಕಾದರೂ ಬದಲಾಯಿಸಿ.",
      },
      "nav-appearance": {
        title: "ಥೀಮ್ & ಅಕ್ಷರ ಗಾತ್ರ",
        description: "ಬಿಸಿಲಿನಲ್ಲಿ ಸುಲಭವಾಗಿ ಓದಲು ಲೈಟ್/ಡಾರ್ಕ್ ಮೋಡ್ ಮತ್ತು ಅಕ್ಷರ ಗಾತ್ರ ಹೊಂದಿಸಿ.",
      },
      "nav-faq": {
        title: "ಪ್ರಶ್ನೆಗಳು",
        description: "ಡೇಟಾ ಮೂಲಗಳು, ಭಾಷೆಗಳು, ಸ್ಥಳ ಮತ್ತು SOS ಕುರಿತು ತ್ವರಿತ ಉತ್ತರಗಳನ್ನು ಓದಿ.",
      },
      "nav-feedback": {
        title: "ಪ್ರತಿಕ್ರಿಯೆ",
        description: "ಮತ್ಸ್ಯವನ್ನು ರೇಟ್ ಮಾಡಿ ಮತ್ತು ಸಲಹೆಗಳು ಅಥವಾ ಸಮಸ್ಯೆಗಳನ್ನು ಸಪೋರ್ಟ್‌ಗೆ ಕಳುಹಿಸಿ.",
      },
      "nav-settings": {
        title: "ಸೆಟ್ಟಿಂಗ್‌ಗಳು",
        description: "ದೋಣಿ ಪ್ರೊಫೈಲ್ ಆಯ್ಕೆಮಾಡಿ, ಸಾಧನಗಳನ್ನು ನಿರ್ವಹಿಸಿ ಅಥವಾ ಈ ಟೂರ್ ಅನ್ನು ಮತ್ತೆ ನೋಡಿ.",
      },
    },
  },
  or: {
    next: "ପରବର୍ତ୍ତୀ",
    previous: "ପଛକୁ",
    done: "ସମ୍ପୂର୍ଣ୍ଣ",
    skip: "ଛାଡ଼ନ୍ତୁ",
    progressTemplate: "{{current}} / {{total}}",
    settingsSectionTitle: "ମାର୍ଗଦର୍ଶିତ ଟୁର୍",
    settingsSectionDesc: "ମତ୍ସ୍ୟର ମୁଖ୍ୟ ଆଇକନ୍ ଏବଂ ସୁବିଧାଗୁଡ଼ିକୁ ପର୍ଯ୍ୟାୟକ୍ରମେ ଜାଣନ୍ତୁ।",
    replayButton: "ଟୁର୍ ପୁଣି ଦେଖନ୍ତୁ",
    steps: {
      "nav-dashboard": {
        title: "ଡ୍ୟାସବୋର୍ଡ",
        description: "ଢେଉ, ପବନ ଏବଂ ଜୁଆର ସହିତ ସୁରକ୍ଷିତ, ସତର୍କତା କିମ୍ବା ଅସୁରକ୍ଷିତ ସ୍ଥିତି ଦେଖନ୍ତୁ।",
      },
      "nav-map": {
        title: "ଉପକୂଳ ମାନଚିତ୍ର",
        description: "ପାଣିପାଗ କ୍ଷେତ୍ର, ମାଛଧରା କ୍ଷେତ୍ର (PFZ), ସାମୁଦ୍ରିକ ସୀମା ଏବଂ ଲାଇଭ୍ ଅବସ୍ଥାନ ଦେଖନ୍ତୁ।",
      },
      "nav-assistant": {
        title: "ମାଝି ସହାୟକ",
        description: "ନିଜ ଭାଷାରେ କହି କିମ୍ବା ଲେଖି ପଚାରନ୍ତୁ ଏବଂ ପ୍ରତ୍ୟେକ ଉତ୍ତରର ଉତ୍ସ ଦେଖନ୍ତୁ।",
      },
      "nav-alerts": {
        title: "ସତର୍କତା",
        description: "ଆପଣଙ୍କ ଅଞ୍ଚଳ ପାଇଁ ପାଣିପାଗ ପରାମର୍ଶ ଏବଂ ସାମୁଦ୍ରିକ ସତର୍କତା ଯାଞ୍ଚ କରନ୍ତୁ।",
      },
      "nav-services": {
        title: "ସେବା ଏବଂ SOS",
        description: "ସଠିକ୍ GPS ଅବସ୍ଥାନ ସେୟାର କରନ୍ତୁ, ଲାଇଭ୍ ସେୟାରିଂ ଆରମ୍ଭ କରନ୍ତୁ କିମ୍ବା SOS ପଞ୍ଜୀକରଣ କରନ୍ତୁ।",
      },
      "nav-language": {
        title: "ଭାଷା",
        description: "ଯେକୌଣସି ସମୟରେ ଇଂରାଜୀ ଏବଂ 10ଟି ଭାରତୀୟ ଭାଷା ମଧ୍ୟରେ ବଦଳାନ୍ତୁ।",
      },
      "nav-appearance": {
        title: "ଥିମ୍ ଏବଂ ଅକ୍ଷର ଆକାର",
        description: "ଖରାରେ ସହଜରେ ପଢ଼ିବା ପାଇଁ ଲାଇଟ୍/ଡାର୍କ ମୋଡ୍ ଏବଂ ଅକ୍ଷର ଆକାର ସଜାଡ଼ନ୍ତୁ।",
      },
      "nav-faq": {
        title: "ପ୍ରଶ୍ନୋତ୍ତର",
        description: "ତଥ୍ୟ ଉତ୍ସ, ଭାଷା, ଅବସ୍ଥାନ ଏବଂ SOS ବିଷୟରେ ତୁରନ୍ତ ଉତ୍ତର ପଢ଼ନ୍ତୁ।",
      },
      "nav-feedback": {
        title: "ମତାମତ",
        description: "ମତ୍ସ୍ୟକୁ ରେଟିଂ ଦିଅନ୍ତୁ ଏବଂ ପରାମର୍ଶ କିମ୍ବା ସମସ୍ୟା ଆମ ସପୋର୍ଟ ଟିମ୍‌କୁ ପଠାନ୍ତୁ।",
      },
      "nav-settings": {
        title: "ସେଟିଂସ୍",
        description: "ଡଙ୍ଗା ପ୍ରୋଫାଇଲ୍ ବାଛନ୍ତୁ, ଡିଭାଇସ୍ ପରିଚାଳନା କରନ୍ତୁ କିମ୍ବା ଏହି ଟୁର୍ ପୁଣି ଦେଖନ୍ତୁ।",
      },
    },
  },
  pa: {
    next: "ਅੱਗੇ",
    previous: "ਪਿੱਛੇ",
    done: "ਪੂਰਾ",
    skip: "ਛੱਡੋ",
    progressTemplate: "{{current}} / {{total}}",
    settingsSectionTitle: "ਗਾਈਡਡ ਟੂਰ",
    settingsSectionDesc: "ਮਤਸਿਆ ਦੇ ਮੁੱਖ ਆਈਕਨ ਅਤੇ ਵਿਸ਼ੇਸ਼ਤਾਵਾਂ ਨੂੰ ਕਦਮ-ਦਰ-ਕਦਮ ਸਮਝੋ।",
    replayButton: "ਟੂਰ ਦੁਬਾਰਾ ਚਲਾਓ",
    steps: {
      "nav-dashboard": {
        title: "ਡੈਸ਼ਬੋਰਡ",
        description: "ਲਹਿਰਾਂ, ਹਵਾ ਅਤੇ ਜਵਾਰ ਸਮੇਤ ਸੁਰੱਖਿਅਤ, ਸਾਵਧਾਨੀ ਜਾਂ ਅਸੁਰੱਖਿਅਤ ਦੀ ਸਪੱਸ਼ਟ ਸਥਿਤੀ ਵੇਖੋ।",
      },
      "nav-map": {
        title: "ਤੱਟੀ ਨਕਸ਼ਾ",
        description: "ਮੌਸਮ ਖੇਤਰ, ਮੱਛੀ ਫੜਨ ਦੇ ਖੇਤਰ (PFZ), ਸਮੁੰਦਰੀ ਹੱਦਾਂ ਅਤੇ ਲਾਈਵ ਟਿਕਾਣਾ ਵੇਖੋ।",
      },
      "nav-assistant": {
        title: "Sagar Mitra ਸਹਾਇਕ",
        description: "ਆਪਣੀ ਭਾਸ਼ਾ ਵਿੱਚ ਬੋਲ ਕੇ ਜਾਂ ਲਿਖ ਕੇ ਪੁੱਛੋ ਅਤੇ ਹਰ ਜਵਾਬ ਦਾ ਸਰੋਤ ਵੇਖੋ।",
      },
      "nav-alerts": {
        title: "ਚੇਤਾਵਨੀਆਂ",
        description: "ਆਪਣੇ ਇਲਾਕੇ ਲਈ ਮੌਸਮ ਸਲਾਹਾਂ ਅਤੇ ਸਮੁੰਦਰੀ ਚੇਤਾਵਨੀਆਂ ਜਾਂਚੋ।",
      },
      "nav-services": {
        title: "ਸੇਵਾਵਾਂ ਅਤੇ SOS",
        description: "ਸਹੀ GPS ਟਿਕਾਣਾ ਸਾਂਝਾ ਕਰੋ, ਲਾਈਵ ਸ਼ੇਅਰਿੰਗ ਸ਼ੁਰੂ ਕਰੋ ਜਾਂ SOS ਦਰਜ ਕਰੋ।",
      },
      "nav-language": {
        title: "ਭਾਸ਼ਾ",
        description: "ਕਿਸੇ ਵੀ ਸਮੇਂ ਅੰਗਰੇਜ਼ੀ ਅਤੇ 10 ਭਾਰਤੀ ਭਾਸ਼ਾਵਾਂ ਵਿੱਚ ਬਦਲੋ।",
      },
      "nav-appearance": {
        title: "ਥੀਮ ਅਤੇ ਅੱਖਰਾਂ ਦਾ ਆਕਾਰ",
        description: "ਧੁੱਪ ਵਿੱਚ ਆਸਾਨੀ ਨਾਲ ਪੜ੍ਹਨ ਲਈ ਲਾਈਟ/ਡਾਰਕ ਮੋਡ ਅਤੇ ਅੱਖਰਾਂ ਦਾ ਆਕਾਰ ਬਦਲੋ।",
      },
      "nav-faq": {
        title: "ਸਵਾਲ-ਜਵਾਬ",
        description: "ਡਾਟਾ ਸਰੋਤਾਂ, ਭਾਸ਼ਾਵਾਂ, ਟਿਕਾਣੇ ਅਤੇ SOS ਬਾਰੇ ਤੁਰੰਤ ਜਵਾਬ ਪੜ੍ਹੋ।",
      },
      "nav-feedback": {
        title: "ਫੀਡਬੈਕ",
        description: "ਮਤਸਿਆ ਨੂੰ ਰੇਟ ਕਰੋ ਅਤੇ ਸੁਝਾਅ ਜਾਂ ਸਮੱਸਿਆ ਸਾਡੀ ਸਪੋਰਟ ਟੀਮ ਨੂੰ ਭੇਜੋ।",
      },
      "nav-settings": {
        title: "ਸੈਟਿੰਗਾਂ",
        description: "ਕਿਸ਼ਤੀ ਪ੍ਰੋਫਾਈਲ ਚੁਣੋ, ਡਿਵਾਈਸ ਪ੍ਰਬੰਧਿਤ ਕਰੋ ਜਾਂ ਇਹ ਟੂਰ ਦੁਬਾਰਾ ਵੇਖੋ।",
      },
    },
  },
};

export function getTourCopy(lang: LangCode): TourCopy {
  const base = tourCopy[lang] ?? tourCopy.en;
  const persona = getAssistantPersona(lang);
  return {
    ...base,
    steps: {
      ...base.steps,
      "nav-assistant": {
        ...base.steps["nav-assistant"],
        title: base.steps["nav-assistant"].title.includes(persona.display)
          ? base.steps["nav-assistant"].title
          : `${persona.display} — ${base.steps["nav-assistant"].title}`,
      },
    },
  };
}
