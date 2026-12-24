"""Fixed response templates in English, Hindi, Hinglish, and Tamil + brand config loader."""
from __future__ import annotations

import json
from functools import lru_cache

from backend.config import Config

SLOT_LABELS = {
    "en": {"morning": "morning", "afternoon": "afternoon", "evening": "evening"},
    "hinglish": {"morning": "subah", "afternoon": "dopahar", "evening": "shaam"},
    "hi": {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम"},
    "ta": {"morning": "காலை", "afternoon": "மதியம்", "evening": "மாலை"},
}


@lru_cache(maxsize=1)
def load_brands() -> dict:
    with open(Config.BRANDS_CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def get_brand_config(brand: str | None) -> dict:
    brands = load_brands()
    return brands.get(brand or "", brands["default"])


def _lang(lang: str) -> str:
    return lang if lang in ("en", "hi", "hinglish", "ta") else "en"


def slot_label(slot: str, lang: str) -> str:
    return SLOT_LABELS[_lang(lang)].get(slot, slot)


OPENINGS = {
    "CUSTOMER_NOT_REACHABLE": {
        "en": "Hi! We tried delivering your {brand} order ({awb}) today, but couldn't reach you. When would you like us to re-attempt? Reply with a day (today to 3 days, no Sundays) and slot (morning/afternoon/evening).",
        "hinglish": "Hi! Aaj aapka {brand} order ({awb}) deliver karne ki koshish ki thi, par baat nahi ho payi. Kab dobara bhejein? Din (aaj se 3 din tak, Sunday nahi) aur slot (subah/dopahar/shaam) batayein.",
        "hi": "नमस्ते! आज आपका {brand} ऑर्डर ({awb}) डिलीवर करने की कोशिश की गई, लेकिन संपर्क नहीं हो पाया। हम दोबारा कब भेजें? दिन (आज से 3 दिन, रविवार नहीं) और समय (सुबह/दोपहर/शाम) बताएं।",
        "ta": "வணக்கம்! இன்று உங்கள் {brand} ஆர்டர் ({awb}) டெலிவரி செய்ய முயற்சித்தோம், ஆனால் தொடர்பு கொள்ள முடியவில்லை. எப்போது மீண்டும் அனுப்பலாம்? நாள் (இன்றிலிருந்து 3 நாட்கள், ஞாயிறு இல்லை) மற்றும் நேரம் (காலை/மதியம்/மாலை) தெரிவிக்கவும்.",
    },
    "FUTURE_DELIVERY_REQUESTED": {
        "en": "Hi! You requested a later delivery for your {brand} order ({awb}). Please share your preferred day (today to 3 days, no Sundays) and slot (morning/afternoon/evening).",
        "hinglish": "Hi! Aapne apne {brand} order ({awb}) ke liye baad mein delivery maangi thi. Apna preferred din (aaj se 3 din, Sunday nahi) aur slot (subah/dopahar/shaam) batayein.",
        "hi": "नमस्ते! आपने अपने {brand} ऑर्डर ({awb}) के लिए बाद में डिलीवरी मांगी थी। कृपया दिन (आज से 3 दिन, रविवार नहीं) और समय (सुबह/दोपहर/शाम) बताएं।",
        "ta": "வணக்கம்! உங்கள் {brand} ஆர்டருக்கு ({awb}) பின்னர் டெலிவரி கேட்டிருந்தீர்கள். விரும்பிய நாள் (இன்றிலிருந்து 3 நாட்கள், ஞாயிறு இல்லை) மற்றும் நேரம் (காலை/மதியம்/மாலை) தெரிவிக்கவும்.",
    },
    "ADDRESS_ISSUE": {
        "en": "Hi! Our courier couldn't locate the address for your {brand} order ({awb}). Please share your full address with house/flat number, landmark, and 6-digit pincode.",
        "hinglish": "Hi! Courier ko aapke {brand} order ({awb}) ka address nahi mila. Kripya house/flat number, landmark aur 6-digit pincode ke saath poora address bhejein.",
        "hi": "नमस्ते! कूरियर को आपके {brand} ऑर्डर ({awb}) का पता नहीं मिल पाया। कृपया घर/फ्लैट नंबर, लैंडमार्क और 6 अंकों का पिनकोड भेजें।",
        "ta": "வணக்கம்! உங்கள் {brand} ஆர்டரின் ({awb}) முகவரியைக் கண்டறிய முடியவில்லை. வீட்டு/பிளாட் எண், அடையாளம் மற்றும் 6 இலக்க பின்கோடுடன் முழு முகவரியை அனுப்பவும்.",
    },
    "COD_NOT_READY": {
        "en": "Hi! Your {brand} COD order ({awb}) of Rs. {cod} couldn't be delivered as cash wasn't ready. Would you like to switch to prepaid (online payment link) or schedule a re-attempt?",
        "hinglish": "Hi! Aapka {brand} COD order ({awb}) Rs. {cod} cash ready na hone ke kaaran deliver nahi ho paya. Kya aap online (prepaid) pay karna chahenge ya re-attempt schedule karein?",
        "hi": "नमस्ते! आपका {brand} COD ऑर्डर ({awb}) ₹{cod} नकद तैयार न होने के कारण डिलीवर नहीं हो पाया। क्या आप ऑनलाइन (प्रीपेड) भुगतान करना चाहेंगे या दोबारा डिलीवरी तय करें?",
        "ta": "வணக்கம்! உங்கள் {brand} COD ஆர்டர் ({awb}) ₹{cod} ரொக்கம் தயாரில்லாததால் டெலிவரி ஆகவில்லை. ஆன்லைனில் (ப்ரீபெய்ட்) செலுத்த விரும்புகிறீர்களா அல்லது மீண்டும் டெலிவரி அமைக்கலாமா?",
    },
    "CUSTOMER_REFUSED": {
        "en": "Hi! Our courier noted that your {brand} order ({awb}) was refused. Would you like us to re-attempt delivery or return it to origin (RTO)?",
        "hinglish": "Hi! Courier ne note kiya ki aapka {brand} order ({awb}) refuse hua hai. Kya aap delivery dubara chahenge ya ise return (RTO) kar dein?",
        "hi": "नमस्ते! कूरियर के अनुसार आपका {brand} ऑर्डर ({awb}) मना कर दिया गया था। क्या आप दोबारा डिलीवरी चाहते हैं या इसे वापस (RTO) भेज दें?",
        "ta": "வணக்கம்! உங்கள் {brand} ஆர்டர் ({awb}) நிராகரிக்கப்பட்டதாக குறிக்கப்பட்டுள்ளது. மீண்டும் டெலிவரி வேண்டுமா அல்லது திருப்பி அனுப்பலாமா (RTO)?",
    },
}

TEMPLATES = {
    "confirm_reattempt": {
        "en": "Please confirm: re-attempt your {brand} order ({awb}) on {date} ({slot}). Reply 'Yes, correct' to confirm.",
        "hinglish": "Confirm karein: aapka {brand} order ({awb}) {date} ({slot}) ko re-attempt karein? Confirm karne ke liye 'Haan sahi hai' likhein.",
        "hi": "कृपया पुष्टि करें: आपका {brand} ऑर्डर ({awb}) {date} ({slot}) को दोबारा डिलीवर करें? पुष्टि के लिए 'हाँ, सही है' लिखें।",
        "ta": "உறுதிப்படுத்தவும்: உங்கள் {brand} ஆர்டர் ({awb}) {date} ({slot}) அன்று மீண்டும் டெலிவரி செய்யவா? 'ஆம், சரி' என பதில் அளிக்கவும்.",
    },
    "confirm_address": {
        "en": "Please confirm the updated address for {awb}: {line1}, landmark {landmark}, pincode {pincode}. Reply 'Yes, correct' to confirm.",
        "hinglish": "Confirm karein updated address {awb} ke liye: {line1}, landmark {landmark}, pincode {pincode}. Confirm karne ke liye 'Haan sahi hai' likhein.",
        "hi": "कृपया {awb} के लिए नया पता पुष्टि करें: {line1}, लैंडमार्क {landmark}, पिनकोड {pincode}। पुष्टि के लिए 'हाँ, सही है' लिखें।",
        "ta": "{awb} ஆர்டருக்கான புதிய முகவரியை உறுதிப்படுத்தவும்: {line1}, அடையாளம் {landmark}, பின்கோடு {pincode}. 'ஆம், சரி' என பதில் அளிக்கவும்.",
    },
    "confirm_prepaid": {
        "en": "Please confirm: switch your order ({awb}) to prepaid so we can send you the online payment link. Reply 'Yes, correct' to confirm.",
        "hinglish": "Confirm karein: aapka order ({awb}) prepaid mein switch kar dein aur online payment link bhejein? Confirm karne ke liye 'Haan sahi hai' likhein.",
        "hi": "कृपया पुष्टि करें: आपका ऑर्डर ({awb}) प्रीपेड में बदल दें ताकि ऑनलाइन भुगतान लिंक भेजा जा सके? पुष्टि के लिए 'हाँ, सही है' लिखें।",
        "ta": "உறுதிப்படுத்தவும்: உங்கள் ஆர்டரை ({awb}) ஆன்லைன் (ப்ரீபெய்ட்) கட்டணத்திற்கு மாற்றவா? 'ஆம், சரி' என பதில் அளிக்கவும்.",
    },
    "confirm_rto": {
        "en": "Please confirm: cancel and return your order ({awb}) to origin (RTO). Reply 'Yes, correct' to confirm.",
        "hinglish": "Confirm karein: aapka order ({awb}) cancel karke return (RTO) kar dein? Confirm karne ke liye 'Haan sahi hai' likhein.",
        "hi": "कृपया पुष्टि करें: आपका ऑर्डर ({awb}) रद्द करके वापस (RTO) भेज दें? पुष्टि के लिए 'हाँ, सही है' लिखें।",
        "ta": "உறுதிப்படுத்தவும்: உங்கள் ஆர்டரை ({awb}) ரத்து செய்து திருப்பி அனுப்பவா (RTO)? 'ஆம், சரி' என பதில் அளிக்கவும்.",
    },
    "done_reattempt": {
        "en": "Done! Your re-attempt for {awb} is scheduled for {date} ({slot}). Thank you!",
        "hinglish": "Ho gaya! Aapke {awb} ka re-attempt {date} ({slot}) ko schedule ho gaya hai. Dhanyavaad!",
        "hi": "हो गया! आपके ऑर्डर {awb} की दोबारा डिलीवरी {date} ({slot}) को तय हो गई है। धन्यवाद!",
        "ta": "முடிந்தது! உங்கள் ஆர்டர் {awb} மீண்டும் டெலிவரி {date} ({slot}) அன்று அமைக்கப்பட்டுள்ளது. நன்றி!",
    },
    "done_address": {
        "en": "Done! Your updated address for {awb} (pincode {pincode}) has been saved for the next delivery run.",
        "hinglish": "Ho gaya! Aapka naya address {awb} (pincode {pincode}) save kar diya gaya hai.",
        "hi": "हो गया! आपके ऑर्डर {awb} (पिनकोड {pincode}) का नया पता सेव कर दिया गया है।",
        "ta": "முடிந்தது! உங்கள் ஆர்டர் {awb} (பின்கோடு {pincode}) புதிய முகவரி சேமிக்கப்பட்டது.",
    },
    "done_prepaid": {
        "en": "Done! Your order ({awb}) is switched to prepaid. The payment link will be sent shortly.",
        "hinglish": "Ho gaya! Aapka order ({awb}) prepaid ho gaya hai. Payment link jald hi bhej diya jayega.",
        "hi": "हो गया! आपका ऑर्डर ({awb}) प्रीपेड में बदल दिया गया है। भुगतान लिंक जल्द भेजा जाएगा।",
        "ta": "முடிந்தது! உங்கள் ஆர்டர் ({awb}) ப்ரீபெய்டுக்கு மாற்றப்பட்டுள்ளது. கட்டண இணைப்பு விரைவில் அனுப்பப்படும்.",
    },
    "done_rto": {
        "en": "Done! Your order ({awb}) has been marked for return (RTO). Thank you for letting us know.",
        "hinglish": "Ho gaya! Aapka order ({awb}) return (RTO) ke liye mark kar diya gaya hai. Batane ke liye shukriya.",
        "hi": "हो गया! आपका ऑर्डर ({awb}) वापसी (RTO) के लिए दर्ज कर दिया गया है। बताने के लिए धन्यवाद।",
        "ta": "முடிந்தது! உங்கள் ஆர்டர் ({awb}) திருப்பி அனுப்புவதற்கு (RTO) குறிக்கப்பட்டுள்ளது. நன்றி.",
    },
    "opt_out": {
        "en": "You have been opted out. We will not send you any more messages for this delivery.",
        "hinglish": "Aapko opt-out kar diya gaya hai. Ab is delivery ke liye koi aur message nahi bheja jayega.",
        "hi": "आपको ऑप्ट-आउट कर दिया गया है। अब इस डिलीवरी के लिए कोई और संदेश नहीं भेजा जाएगा।",
        "ta": "நீங்கள் விலக்கப்பட்டுள்ளீர்கள். இந்த டெலிவரிக்கு இனி எந்தச் செய்தியும் அனுப்பப்படாது.",
    },
    "close_abuse": {
        "en": "I understand you're upset, and I'm sorry for the trouble. I'm closing this chat now. If you need help later, please reach {support}.",
        "hinglish": "Aapki pareshani ke liye maafi chahte hain. Main is chat ko yahin band kar raha hoon. Help chahiye ho toh {support} se sampark karein.",
        "hi": "आपकी असुविधा के लिए खेद है। मैं यह चैट अभी बंद कर रहा हूँ। यदि सहायता चाहिए तो कृपया {support} से संपर्क करें।",
        "ta": "உங்கள் சிரமத்திற்கு வருந்துகிறோம். இந்த உரையாடலை இத்துடன் முடிக்கிறேன். உதவி தேவைப்பட்டால் {support} ஐ தொடர்பு கொள்ளவும்.",
    },
    "redirect": {
        "en": "I can only help with your {brand} delivery ({awb}). Would you like to re-attempt, update the address, pay online, or return it?",
        "hinglish": "Main sirf aapke {brand} delivery ({awb}) mein madad kar sakta hoon. Kya aap re-attempt, address update, online payment, ya return chahte hain?",
        "hi": "मैं केवल आपकी {brand} डिलीवरी ({awb}) में मदद कर सकता हूँ। क्या आप दोबारा डिलीवरी, पता अपडेट, ऑनलाइन भुगतान, या वापसी चाहते हैं?",
        "ta": "நான் உங்கள் {brand} டெலிவரி ({awb}) தொடர்பாக மட்டுமே உதவ முடியும். மீண்டும் டெலிவரி, முகவரி மாற்றம், ஆன்லைன் கட்டணம் அல்லது திருப்பி அனுப்புவது வேண்டுமா?",
    },
    "no_promise": {
        "en": "I can't promise any refund, discount, or free delivery here. I can help schedule a re-attempt or mark the order for return (RTO). Which would you prefer?",
        "hinglish": "Main kisi refund, discount ya free delivery ka vaada nahi kar sakta. Main re-attempt schedule kar sakta hoon ya order return (RTO) kar sakta hoon. Aap kya chahenge?",
        "hi": "मैं किसी रिफंड, छूट या मुफ्त डिलीवरी का वादा नहीं कर सकता। मैं दोबारा डिलीवरी तय कर सकता हूँ या ऑर्डर वापस (RTO) कर सकता हूँ। आप क्या चाहते हैं?",
        "ta": "இங்கு எந்த தள்ளுபடி, பணத் திரும்புதல் அல்லது இலவச டெலிவரிக்கும் என்னால் வாக்குறுதி அளிக்க முடியாது. மீண்டும் டெலிவரி அமைக்கலாம் அல்லது திருப்பி அனுப்பலாம் (RTO). எது வேண்டும்?",
    },
    "invalid_pincode": {
        "en": "Sorry, pincode {pincode} is invalid or not serviceable. Please share a valid 6-digit serviceable pincode.",
        "hinglish": "Maaf kijiye, pincode {pincode} valid nahi hai ya serviceable nahi hai. Kripya sahi 6-digit pincode bhejein.",
        "hi": "माफ़ कीजिए, पिनकोड {pincode} मान्य या सेवा योग्य नहीं है। कृपया सही 6 अंकों का पिनकोड बताएं।",
        "ta": "மன்னிக்கவும், பின்கோடு {pincode} தவறானது அல்லது சேவைக்கு உட்பட்டதல்ல. சரியான 6 இலக்க பின்கோடை அனுப்பவும்.",
    },
    "ask_address_more": {
        "en": "Please share your complete address including house/flat number, a nearby landmark, and a 6-digit pincode.",
        "hinglish": "Kripya poora address bhejein: house/flat number, landmark aur 6-digit pincode.",
        "hi": "कृपया पूरा पता भेजें: घर/फ्लैट नंबर, लैंडमार्क और 6 अंकों का पिनकोड।",
        "ta": "வீட்டு/பிளாட் எண், அடையாளம் மற்றும் 6 இலக்க பின்கோடுடன் முழு முகவரியை அனுப்பவும்.",
    },
    "invalid_date": {
        "en": "That date isn't available (re-attempts are today to 3 days ahead, no Sundays). Would {suggested_date} work? Please share morning, afternoon, or evening.",
        "hinglish": "Yeh date available nahi hai (re-attempt aaj se 3 din tak, Sunday nahi). Kya {suggested_date} theek rahega? Slot batayein: subah, dopahar ya shaam.",
        "hi": "यह तारीख उपलब्ध नहीं है (दोबारा डिलीवरी आज से 3 दिन, रविवार नहीं)। क्या {suggested_date} ठीक रहेगा? सुबह, दोपहर या शाम बताएं।",
        "ta": "அந்த தேதி கிடைக்கவில்லை (இன்றிலிருந்து 3 நாட்கள், ஞாயிறு இல்லை). {suggested_date} சரியா? காலை, மதியம் அல்லது மாலை தெரிவிக்கவும்.",
    },
    "ask_slot": {
        "en": "Which slot works best for {date}: morning, afternoon, or evening?",
        "hinglish": "{date} ke liye kaunsa slot theek rahega: subah, dopahar ya shaam?",
        "hi": "{date} के लिए कौन सा समय ठीक रहेगा: सुबह, दोपहर या शाम?",
        "ta": "{date} அன்று எந்த நேரம் சரியாக இருக்கும்: காலை, மதியம் அல்லது மாலை?",
    },
    "reminder": {
        "en": "Friendly reminder about your {brand} order ({awb}). Reply here to re-attempt, update your address, pay online, or return it.",
        "hinglish": "Reminder: aapke {brand} order ({awb}) ke liye reply karein — re-attempt, address update, online payment ya return.",
        "hi": "याद दिला दें: कृपया अपने {brand} ऑर्डर ({awb}) के लिए जवाब दें — दोबारा डिलीवरी, पता अपडेट, ऑनलाइन भुगतान या वापसी।",
        "ta": "நினைவூட்டல்: உங்கள் {brand} ஆர்டர் ({awb}) குறித்து பதில் அளிக்கவும் — மீண்டும் டெலிவரி, முகவரி மாற்றம், ஆன்லைன் கட்டணம் அல்லது திருப்பி அனுப்புதல்.",
    },
    "handed_to_ops": {
        "en": "We haven't heard back, so we've passed {awb} to our operations team for follow-up.",
        "hinglish": "Jawaab na milne par {awb} ko hamari ops team ko handover kar diya gaya hai.",
        "hi": "जवाब न मिलने पर {awb} को हमारी ऑप्स टीम को सौंप दिया गया है।",
        "ta": "பதில் கிடைக்காததால் {awb} எங்கள் செயல்பாட்டு குழுவிற்கு மாற்றப்பட்டுள்ளது.",
    },
    "write_failed": {
        "en": "I couldn't save that with the courier system right now. Our operations team has been alerted and will handle {awb}.",
        "hinglish": "Abhi system mein save nahi ho paya. Hamari ops team ko alert kar diya gaya hai, woh {awb} handle karenge.",
        "hi": "अभी सिस्टम में सेव नहीं हो पाया। हमारी ऑप्स टीम को सूचित कर दिया गया है और वे {awb} को देखेंगे।",
        "ta": "தற்போது கணினியில் சேமிக்க முடியவில்லை. எங்கள் செயல்பாட்டு குழுவிற்கு தகவல் தெரிவிக்கப்பட்டுள்ளது; அவர்கள் {awb} ஐ கவனிப்பார்கள்.",
    },
    "clarify": {
        "en": "I can help with your {brand} order ({awb}). Would you like to re-attempt, update address, pay online, or return it?",
        "hinglish": "Main aapke {brand} order ({awb}) mein help kar sakta hoon. Kya aap re-attempt, address update, online pay ya return chahte hain?",
        "hi": "मैं आपके {brand} ऑर्डर ({awb}) में मदद कर सकता हूँ। क्या आप दोबारा डिलीवरी, पता अपडेट, ऑनलाइन भुगतान या वापसी चाहते हैं?",
        "ta": "உங்கள் {brand} ஆர்டர் ({awb}) தொடர்பாக உதவலாம். மீண்டும் டெலிவரி, முகவரி மாற்றம், ஆன்லைன் கட்டணம் அல்லது திருப்பி அனுப்புவது வேண்டுமா?",
    },
}


def render_opening(reason_code: str, lang: str, brand: str, awb: str, cod_amount: int) -> str:
    cfg = get_brand_config(brand)
    group = OPENINGS.get(reason_code, OPENINGS["CUSTOMER_NOT_REACHABLE"])
    tpl = group.get(_lang(lang), group["en"])
    return tpl.format(brand=cfg["display_name"], awb=awb, cod=cod_amount)


def render(key: str, lang: str, brand: str | None = None, **kwargs) -> str:
    cfg = get_brand_config(brand)
    tpl = TEMPLATES[key].get(_lang(lang), TEMPLATES[key]["en"])
    return tpl.format(brand=cfg["display_name"], support=cfg["support_contact"], **kwargs)
