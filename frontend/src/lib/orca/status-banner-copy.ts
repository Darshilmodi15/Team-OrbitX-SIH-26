import type { LangCode } from "./i18n";

export interface StatusBannerCopy {
  loginUnavailable: string;
  checkAgain: string;
  checking: string;
}

export const statusBannerCopy: Record<LangCode, StatusBannerCopy> = {
  en: {
    loginUnavailable: "Login is temporarily unavailable. We are fixing it.",
    checkAgain: "Check again",
    checking: "Checking…",
  },
  hi: {
    loginUnavailable: "लॉगिन अस्थायी रूप से अनुपलब्ध है। हम इसे ठीक कर रहे हैं।",
    checkAgain: "फिर से जाँचें",
    checking: "जाँच हो रही है…",
  },
  gu: {
    loginUnavailable: "લોગિન હાલ પૂરતું ઉપલબ્ધ નથી. અમે તેને ઠીક કરી રહ્યા છીએ.",
    checkAgain: "ફરી તપાસો",
    checking: "તપાસી રહ્યું છે…",
  },
  mr: {
    loginUnavailable: "लॉगिन तात्पुरते अनुपलब्ध आहे. आम्ही ते दुरुस्त करत आहोत.",
    checkAgain: "पुन्हा तपासा",
    checking: "तपासत आहे…",
  },
  ta: {
    loginUnavailable: "உள்நுழைவு தற்காலிகமாக கிடைக்கவில்லை. நாங்கள் அதைச் சரிசெய்து வருகிறோம்.",
    checkAgain: "மீண்டும் சரிபார்க்கவும்",
    checking: "சரிபார்க்கிறது…",
  },
  te: {
    loginUnavailable: "లాగిన్ తాత్కాలికంగా అందుబాటులో లేదు. మేము దానిని సరిచేస్తున్నాము.",
    checkAgain: "మళ్లీ తనిఖీ చేయండి",
    checking: "తనిఖీ చేస్తోంది…",
  },
  ml: {
    loginUnavailable: "ലോഗിൻ താൽക്കാലികമായി ലഭ്യമല്ല. ഞങ്ങൾ അത് ശരിയാക്കുകയാണ്.",
    checkAgain: "വീണ്ടും പരിശോധിക്കുക",
    checking: "പരിശോധിക്കുന്നു…",
  },
  bn: {
    loginUnavailable: "লগইন সাময়িকভাবে অনুপলব্ধ। আমরা এটি ঠিক করছি।",
    checkAgain: "আবার পরীক্ষা করুন",
    checking: "পরীক্ষা করা হচ্ছে…",
  },
  kn: {
    loginUnavailable: "ಲಾಗಿನ್ ತಾತ್ಕಾಲಿಕವಾಗಿ ಲಭ್ಯವಿಲ್ಲ. ನಾವು ಅದನ್ನು ಸರಿಪಡಿಸುತ್ತಿದ್ದೇವೆ.",
    checkAgain: "ಮತ್ತೆ ಪರಿಶೀಲಿಸಿ",
    checking: "ಪರಿಶೀಲಿಸಲಾಗುತ್ತಿದೆ…",
  },
  or: {
    loginUnavailable: "ଲଗଇନ୍ ସାମୟିକ ଭାବେ ଉପଲବ୍ଧ ନାହିଁ। ଆମେ ଏହାକୁ ଠିକ୍ କରୁଛୁ।",
    checkAgain: "ପୁଣି ଯାଞ୍ଚ କରନ୍ତୁ",
    checking: "ଯାଞ୍ଚ ହେଉଛି…",
  },
  pa: {
    loginUnavailable: "ਲੌਗਇਨ ਅਸਥਾਈ ਤੌਰ 'ਤੇ ਉਪਲਬਧ ਨਹੀਂ ਹੈ। ਅਸੀਂ ਇਸ ਨੂੰ ਠੀਕ ਕਰ ਰਹੇ ਹਾਂ।",
    checkAgain: "ਦੁਬਾਰਾ ਜਾਂਚੋ",
    checking: "ਜਾਂਚ ਹੋ ਰਹੀ ਹੈ…",
  },
};
