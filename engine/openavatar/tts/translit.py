"""English words and names inside Hindi, Kannada or Assamese answers, written the way they sound, so that Indian voices can say them.
Common words and names come from lists; the rest are respelled by rule, with separate rules for Indian and for English words."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from ..knowledge.phonetic import common_words

LETTERS = {
    "hi": "ए बी सी डी ई एफ़ जी एच आई जे के एल एम एन ओ पी क्यू आर एस टी यू वी डब्ल्यू एक्स वाई ज़ेड".split(),
    "kn": "ಎ ಬಿ ಸಿ ಡಿ ಇ ಎಫ್ ಜಿ ಎಚ್ ಐ ಜೆ ಕೆ ಎಲ್ ಎಂ ಎನ್ ಒ ಪಿ ಕ್ಯೂ ಆರ್ ಎಸ್ ಟಿ ಯು ವಿ ಡಬ್ಲ್ಯೂ ಎಕ್ಸ್ ವೈ ಝಡ್".split(),
    "as": "এ বি চি ডি ই এফ জি এইচ আই জে কে এল এম এন অ' পি কিউ আৰ এছ টি ইউ ভি ডাব্লিউ এক্স ৱাই জেড".split(),
}

# English: (Devanagari, Kannada)
_KNOWN: dict[str, tuple[str, str]] = {
    "engine": ("इंजन", "ಎಂಜಿನ್"), "engines": ("इंजन", "ಎಂಜಿನ್‌ಗಳು"), "steam": ("स्टीम", "ಸ್ಟೀಮ್"), "museum": ("म्यूज़ियम", "ಮ್ಯೂಸಿಯಂ"), "science": ("साइंस", "ಸೈನ್ಸ್"),
    "gallery": ("गैलरी", "ಗ್ಯಾಲರಿ"), "computer": ("कंप्यूटर", "ಕಂಪ್ಯೂಟರ್"), "machine": ("मशीन", "ಮಷೀನ್"), "motor": ("मोटर", "ಮೋಟಾರ್"), "train": ("ट्रेन", "ಟ್ರೈನ್"),
    "ticket": ("टिकट", "ಟಿಕೆಟ್"), "robot": ("रोबोट", "ರೋಬೋಟ್"), "robo": ("रोबो", "ರೋಬೋ"), "internet": ("इंटरनेट", "ಇಂಟರ್ನೆಟ್"), "electric": ("इलेक्ट्रिक", "ಎಲೆಕ್ಟ್ರಿಕ್"), "electricity": ("इलेक्ट्रिसिटी", "ಎಲೆಕ್ಟ್ರಿಸಿಟಿ"),
    "power": ("पावर", "ಪವರ್"), "energy": ("एनर्जी", "ಎನರ್ಜಿ"), "piston": ("पिस्टन", "ಪಿಸ್ಟನ್"), "cylinder": ("सिलेंडर", "ಸಿಲಿಂಡರ್"), "boiler": ("बॉयलर", "ಬಾಯ್ಲರ್"),
    "turbine": ("टरबाइन", "ಟರ್ಬೈನ್"), "valve": ("वाल्व", "ವಾಲ್ವ್"), "wheel": ("व्हील", "ವೀಲ್"), "dam": ("डैम", "ಡ್ಯಾಮ್"), "aeroplane": ("एयरोप्लेन", "ಏರೋಪ್ಲೇನ್"),
    "airplane": ("एयरोप्लेन", "ಏರೋಪ್ಲೇನ್"), "aircraft": ("एयरक्राफ्ट", "ಏರ್‌ಕ್ರಾಫ್ಟ್"), "rocket": ("रॉकेट", "ರಾಕೆಟ್"), "satellite": ("सैटेलाइट", "ಸ್ಯಾಟಲೈಟ್"), "space": ("स्पेस", "ಸ್ಪೇಸ್"),
    "planet": ("प्लैनेट", "ಪ್ಲಾನೆಟ್"), "gravity": ("ग्रैविटी", "ಗ್ರಾವಿಟಿ"), "light": ("लाइट", "ಲೈಟ್"), "sound": ("साउंड", "ಸೌಂಡ್"), "model": ("मॉडल", "ಮಾಡೆಲ್"),
    "show": ("शो", "ಶೋ"), "floor": ("फ़्लोर", "ಫ್ಲೋರ್"), "counter": ("काउंटर", "ಕೌಂಟರ್"), "lift": ("लिफ़्ट", "ಲಿಫ್ಟ್"), "toilet": ("टॉयलेट", "ಟಾಯ್ಲೆಟ್"), "parking": ("पार्किंग", "ಪಾರ್ಕಿಂಗ್"),
    "school": ("स्कूल", "ಸ್ಕೂಲ್"), "student": ("स्टूडेंट", "ಸ್ಟೂಡೆಂಟ್"), "students": ("स्टूडेंट्स", "ಸ್ಟೂಡೆಂಟ್ಸ್"), "camera": ("कैमरा", "ಕ್ಯಾಮೆರಾ"), "video": ("वीडियो", "ವಿಡಿಯೋ"), "radio": ("रेडियो", "ರೇಡಿಯೋ"),
    "television": ("टेलीविज़न", "ಟೆಲಿವಿಷನ್"), "telephone": ("टेलीफ़ोन", "ಟೆಲಿಫೋನ್"), "phone": ("फ़ोन", "ಫೋನ್"), "battery": ("बैटरी", "ಬ್ಯಾಟರಿ"), "magnet": ("मैग्नेट", "ಮ್ಯಾಗ್ನೆಟ್"),
    "technology": ("टेक्नोलॉजी", "ಟೆಕ್ನಾಲಜಿ"), "technological": ("टेक्नोलॉजिकल", "ಟೆಕ್ನಾಲಜಿಕಲ್"), "industrial": ("इंडस्ट्रियल", "ಇಂಡಸ್ಟ್ರಿಯಲ್"), "university": ("यूनिवर्सिटी", "ಯೂನಿವರ್ಸಿಟಿ"),
    "wright": ("राइट", "ರೈಟ್"), "flyer": ("फ़्लायर", "ಫ್ಲೈಯರ್"), "brothers": ("ब्रदर्स", "ಬ್ರದರ್ಸ್"), "bangalore": ("बैंगलोर", "ಬೆಂಗಳೂರು"), "bengaluru": ("बेंगलुरु", "ಬೆಂಗಳೂರು"),
    "mysore": ("मैसूर", "ಮೈಸೂರು"), "karnataka": ("कर्नाटक", "ಕರ್ನಾಟಕ"), "india": ("इंडिया", "ಇಂಡಿಯಾ"), "visvesvaraya": ("विश्वेश्वरय्या", "ವಿಶ್ವೇಶ್ವರಯ್ಯ"), "sir": ("सर", "ಸರ್"),
    "ok": ("ओके", "ಓಕೆ"), "please": ("प्लीज़", "ಪ್ಲೀಸ್"), "the": ("द", "ದಿ"), "of": ("ऑफ़", "ಆಫ್"), "and": ("एंड", "ಆಂಡ್"), "x-ray": ("एक्स-रे", "ಎಕ್ಸ್-ರೇ"), "laser": ("लेज़र", "ಲೇಸರ್"), "radar": ("रडार", "ರಾಡಾರ್"),
}

# Names that visitors of an Indian museum are likely to hear. Roman spelling hides long vowels, so rules alone get many of them wrong.
_NAMES: dict[str, tuple[str, str]] = {
    # titles
    "dr": ("डॉ.", "ಡಾ."), "doctor": ("डॉक्टर", "ಡಾಕ್ಟರ್"), "mr": ("मिस्टर", "ಮಿಸ್ಟರ್"), "mrs": ("मिसेज़", "ಮಿಸೆಸ್"), "ms": ("मिस", "ಮಿಸ್"), "prof": ("प्रो.", "ಪ್ರೊ."), "professor": ("प्रोफ़ेसर", "ಪ್ರೊಫೆಸರ್"),
    "shri": ("श्री", "ಶ್ರೀ"), "sri": ("श्री", "ಶ್ರೀ"), "smt": ("श्रीमती", "ಶ್ರೀಮತಿ"), "guide": ("गाइड", "ಗೈಡ್"),
    # first names
    "asha": ("आशा", "ಆಶಾ"), "arjun": ("अर्जुन", "ಅರ್ಜುನ್"), "arjuna": ("अर्जुन", "ಅರ್ಜುನ"), "meera": ("मीरा", "ಮೀರಾ"), "mira": ("मीरा", "ಮೀರಾ"), "rao": ("राव", "ರಾವ್"), "ravi": ("रवि", "ರವಿ"),
    "kiran": ("किरण", "ಕಿರಣ್"), "anita": ("अनिता", "ಅನಿತಾ"), "sunita": ("सुनीता", "ಸುನೀತಾ"), "kavita": ("कविता", "ಕವಿತಾ"), "kavitha": ("कविता", "ಕವಿತಾ"), "geeta": ("गीता", "ಗೀತಾ"), "geetha": ("गीता", "ಗೀತಾ"),
    "lakshmi": ("लक्ष्मी", "ಲಕ್ಷ್ಮಿ"), "laxmi": ("लक्ष्मी", "ಲಕ್ಷ್ಮಿ"), "priya": ("प्रिया", "ಪ್ರಿಯಾ"), "deepa": ("दीपा", "ದೀಪಾ"), "deepak": ("दीपक", "ದೀಪಕ್"), "rahul": ("राहुल", "ರಾಹುಲ್"), "rohan": ("रोहन", "ರೋಹನ್"),
    "vidya": ("विद्या", "ವಿದ್ಯಾ"), "nandini": ("नंदिनी", "ನಂದಿನಿ"), "gowri": ("गौरी", "ಗೌರಿ"), "gauri": ("गौरी", "ಗೌರಿ"), "savitri": ("सावित्री", "ಸಾವಿತ್ರಿ"), "savithri": ("सावित्री", "ಸಾವಿತ್ರಿ"),
    "shankar": ("शंकर", "ಶಂಕರ್"), "ramesh": ("रमेश", "ರಮೇಶ್"), "suresh": ("सुरेश", "ಸುರೇಶ್"), "mahesh": ("महेश", "ಮಹೇಶ್"), "ganesh": ("गणेश", "ಗಣೇಶ್"), "rajesh": ("राजेश", "ರಾಜೇಶ್"), "krishna": ("कृष्णा", "ಕೃಷ್ಣಾ"),
    "anjali": ("अंजलि", "ಅಂಜಲಿ"), "kavya": ("काव्या", "ಕಾವ್ಯಾ"), "ananya": ("अनन्या", "ಅನನ್ಯಾ"), "aditi": ("अदिति", "ಅದಿತಿ"), "aditya": ("आदित्य", "ಆದಿತ್ಯ"), "basava": ("बसव", "ಬಸವ"), "kaveri": ("कावेरी", "ಕಾವೇರಿ"),
    "cauvery": ("कावेरी", "ಕಾವೇರಿ"), "ganga": ("गंगा", "ಗಂಗಾ"), "maya": ("माया", "ಮಾಯಾ"), "raj": ("राज", "ರಾಜ್"), "raja": ("राजा", "ರಾಜ"), "rani": ("रानी", "ರಾಣಿ"), "ram": ("राम", "ರಾಮ್"), "rama": ("राम", "ರಾಮ"), "sita": ("सीता", "ಸೀತಾ"),
    "kumar": ("कुमार", "ಕುಮಾರ್"), "singh": ("सिंह", "ಸಿಂಗ್"), "sharma": ("शर्मा", "ಶರ್ಮಾ"), "gowda": ("गौड़ा", "ಗೌಡ"), "reddy": ("रेड्डी", "ರೆಡ್ಡಿ"), "iyer": ("अय्यर", "ಅಯ್ಯರ್"), "patel": ("पटेल", "ಪಟೇಲ್"), "vikram": ("विक्रम", "ವಿಕ್ರಮ್"),
    # people of science and history
    "raman": ("रमन", "ರಾಮನ್"), "bhabha": ("भाभा", "ಭಾಭಾ"), "kalam": ("कलाम", "ಕಲಾಂ"), "sarabhai": ("साराभाई", "ಸಾರಾಭಾಯಿ"), "ramanujan": ("रामानुजन", "ರಾಮಾನುಜನ್"), "aryabhata": ("आर्यभट", "ಆರ್ಯಭಟ"),
    "bhaskara": ("भास्कर", "ಭಾಸ್ಕರ"), "bose": ("बोस", "ಬೋಸ್"), "tata": ("टाटा", "ಟಾಟಾ"), "gandhi": ("गांधी", "ಗಾಂಧಿ"), "nehru": ("नेहरू", "ನೆಹರು"), "tagore": ("टैगोर", "ಟ್ಯಾಗೋರ್"), "tipu": ("टीपू", "ಟಿಪ್ಪು"), "sultan": ("सुल्तान", "ಸುಲ್ತಾನ್"),
    "wadiyar": ("वाडियार", "ಒಡೆಯರ್"), "wodeyar": ("वाडियार", "ಒಡೆಯರ್"), "kempegowda": ("केम्पेगौड़ा", "ಕೆಂಪೇಗೌಡ"), "mokshagundam": ("मोक्षगुंडम", "ಮೋಕ್ಷಗುಂಡಂ"), "vishweshwaraiah": ("विश्वेश्वरैया", "ವಿಶ್ವೇಶ್ವರಯ್ಯ"),
    "newton": ("न्यूटन", "ನ್ಯೂಟನ್"), "einstein": ("आइंस्टीन", "ಐನ್‌ಸ್ಟೈನ್"), "edison": ("एडिसन", "ಎಡಿಸನ್"), "faraday": ("फैराडे", "ಫ್ಯಾರಡೆ"), "tesla": ("टेस्ला", "ಟೆಸ್ಲಾ"), "volta": ("वोल्टा", "ವೋಲ್ಟಾ"), "ampere": ("एम्पीयर", "ಆಂಪಿಯರ್"),
    "galileo": ("गैलीलियो", "ಗೆಲಿಲಿಯೋ"), "darwin": ("डार्विन", "ಡಾರ್ವಿನ್"), "marconi": ("मार्कोनी", "ಮಾರ್ಕೋನಿ"), "curie": ("क्यूरी", "ಕ್ಯೂರಿ"), "watt": ("वाट", "ವ್ಯಾಟ್"), "james": ("जेम्स", "ಜೇಮ್ಸ್"), "hubble": ("हबल", "ಹಬಲ್"),
    "apollo": ("अपोलो", "ಅಪೋಲೋ"), "graham": ("ग्राहम", "ಗ್ರಹಾಂ"), "bell": ("बेल", "ಬೆಲ್"), "archimedes": ("आर्किमिडीज़", "ಆರ್ಕಿಮಿಡಿಸ್"), "pascal": ("पास्कल", "ಪ್ಯಾಸ್ಕಲ್"), "turing": ("ट्यूरिंग", "ಟ್ಯೂರಿಂಗ್"), "babbage": ("बैबेज", "ಬ್ಯಾಬೇಜ್"),
    # places
    "mumbai": ("मुंबई", "ಮುಂಬೈ"), "delhi": ("दिल्ली", "ದೆಹಲಿ"), "chennai": ("चेन्नई", "ಚೆನ್ನೈ"), "kolkata": ("कोलकाता", "ಕೋಲ್ಕತ್ತಾ"), "calcutta": ("कलकत्ता", "ಕಲ್ಕತ್ತಾ"), "hyderabad": ("हैदराबाद", "ಹೈದರಾಬಾದ್"), "guwahati": ("गुवाहाटी", "ಗುವಾಹಟಿ"),
    "mysuru": ("मैसूरु", "ಮೈಸೂರು"), "cubbon": ("कब्बन", "ಕಬ್ಬನ್"), "lalbagh": ("लालबाग", "ಲಾಲ್‌ಬಾಗ್"), "nandi": ("नंदी", "ನಂದಿ"), "kolar": ("कोलार", "ಕೋಲಾರ"), "hampi": ("हम्पी", "ಹಂಪಿ"), "mangaluru": ("मंगलुरु", "ಮಂಗಳೂರು"),
    "hubballi": ("हुब्बल्ली", "ಹುಬ್ಬಳ್ಳಿ"), "dharwad": ("धारवाड़", "ಧಾರವಾಡ"), "belagavi": ("बेलगावी", "ಬೆಳಗಾವಿ"), "kalaburagi": ("कलबुर्गी", "ಕಲಬುರಗಿ"), "shivanasamudra": ("शिवनसमुद्र", "ಶಿವನಸಮುದ್ರ"), "sharavathi": ("शरावती", "ಶರಾವತಿ"),
    "jog": ("जोग", "ಜೋಗ"), "tungabhadra": ("तुंगभद्रा", "ತುಂಗಭದ್ರಾ"), "andaman": ("अंडमान", "ಅಂಡಮಾನ್"), "goa": ("गोवा", "ಗೋವಾ"), "kerala": ("केरल", "ಕೇರಳ"), "bharat": ("भारत", "ಭಾರತ"), "himalaya": ("हिमालय", "ಹಿಮಾಲಯ"), "vidhana": ("विधान", "ವಿಧಾನ"), "soudha": ("सौध", "ಸೌಧ"),
    "namma": ("नम्मा", "ನಮ್ಮ"), "chandrayaan": ("चंद्रयान", "ಚಂದ್ರಯಾನ"), "mangalyaan": ("मंगलयान", "ಮಂಗಳಯಾನ"), "gaganyaan": ("गगनयान", "ಗಗನಯಾನ"), "pragyan": ("प्रज्ञान", "ಪ್ರಜ್ಞಾನ"), "tejas": ("तेजस", "ತೇಜಸ್"), "akash": ("आकाश", "ಆಕಾಶ್"),
}

# Assamese writes borrowed words in its own way: "s" is চ or ছ, because স is the sound "kh"
_AS: dict[str, str] = {
    # science centre and museum
    "museum": "মিউজিয়াম", "gallery": "গেলেৰী", "galleries": "গেলেৰী", "theatre": "থিয়েটাৰ", "theater": "থিয়েটাৰ", "planetarium": "প্লেনেটেৰিয়াম", "ticket": "টিকট", "tickets": "টিকট", "counter": "কাউণ্টাৰ",
    "computer": "কম্পিউটাৰ", "internet": "ইণ্টাৰনেট", "robot": "ৰবট", "robo": "ৰবো", "science": "চায়েন্স", "city": "চিটি", "centre": "চেণ্টাৰ", "center": "চেণ্টাৰ", "engine": "ইঞ্জিন", "engines": "ইঞ্জিন",
    "machine": "মেচিন", "motor": "মটৰ", "electricity": "ইলেক্ট্ৰিচিটি", "electric": "ইলেক্ট্ৰিক", "energy": "এনাৰ্জি", "power": "পাৱাৰ", "show": "শ্ব'", "shows": "শ্ব'", "floor": "ফ্ল'ৰ", "lift": "লিফ্ট", "toilet": "টয়লেট",
    "parking": "পাৰ্কিং", "canteen": "কেণ্টিন", "cafe": "কেফে", "shop": "শ্বপ", "school": "স্কুল", "student": "ষ্টুডেণ্ট", "students": "ষ্টুডেণ্ট", "film": "ফিল্ম", "video": "ভিডিঅ'", "photo": "ফটো", "rocket": "ৰকেট",
    "satellite": "চেটেলাইট", "telescope": "টেলিস্ক'প", "space": "স্পেচ", "eureka": "ইউৰেকা", "odyssey": "অডিচি", "building": "বিল্ডিং", "digital": "ডিজিটেল", "adventure": "এডভেঞ্চাৰ", "astronomy": "এষ্ট্ৰনমি",
    "hydrogen": "হাইড্ৰ'জেন", "oxygen": "অক্সিজেন", "nitrogen": "নাইট্ৰ'জেন", "carbon": "কাৰ্বন", "helium": "হিলিয়াম", "pendulum": "পেণ্ডুলাম", "camera": "কেমেৰা", "dinosaur": "ডাইন'চৰ", "simulator": "চিমুলেটৰ",
    "sphere": "স্ফিয়াৰ", "knowledge": "নলেজ", "omni": "অমনি", "vr": "ভি আৰ", "ai": "এ আই", "lion": "লায়ন", "carved": "কাৰ্ভড", "time": "টাইম", "ascent": "এচেণ্ট", "exhibition": "এক্সিবিশ্বন", "exhibit": "এক্সিবিট",
    "minute": "মিনিট", "app": "এপ", "wifi": "ৱাই ফাই", "phone": "ফোন", "mobile": "ম'বাইল", "website": "ৱেবচাইট", "online": "অনলাইন", "map": "মেপ", "gate": "গেট", "bus": "বাছ", "train": "ট্ৰেইন", "car": "কাৰ",
    "help": "হেল্প", "desk": "ডেস্ক", "office": "অফিচ", "ok": "অ'কে", "sorry": "ছৰি", "please": "প্লিজ", "the": "দ্য", "of": "অৱ", "and": "এণ্ড", "in": "ইন", "on": "অন", "gravity": "গ্ৰেভিটি", "laser": "লেজাৰ", "light": "লাইট",
    "sound": "চাউণ্ড", "technology": "টেকনলজি", "industrial": "ইণ্ডাষ্ট্ৰিয়েল", "national": "নেশ্বনেল", "council": "কাউঞ্চিল", "museums": "মিউজিয়ামছ", "hall": "হল", "park": "পাৰ্ক", "dome": "ডোম", "x-ray": "এক্স ৰে",
    "guide": "গাইড", "sir": "ছাৰ", "madam": "মেডাম", "dr": "ড°", "doctor": "ডক্টৰ", "mr": "মিষ্টাৰ", "mrs": "মিচেছ", "ms": "মিছ", "prof": "প্ৰফেচৰ", "shri": "শ্ৰী", "sri": "শ্ৰী", "smt": "শ্ৰীমতী",
    # places
    "assam": "অসম", "guwahati": "গুৱাহাটী", "sonapur": "সোণাপুৰ", "tepesia": "টেপেচিয়া", "kamrup": "কামৰূপ", "brahmaputra": "ব্ৰহ্মপুত্ৰ", "kaziranga": "কাজিৰঙা", "majuli": "মাজুলী", "dibrugarh": "ডিব্ৰুগড়", "jorhat": "যোৰহাট",
    "tezpur": "তেজপুৰ", "silchar": "শিলচৰ", "nagaon": "নগাঁও", "bongaigaon": "বঙাইগাঁও", "tinsukia": "তিনিচুকীয়া", "sivasagar": "শিৱসাগৰ", "shillong": "শ্বিলং", "meghalaya": "মেঘালয়", "dispur": "দিছপুৰ", "kamakhya": "কামাখ্যা",
    "khanapara": "খানাপাৰা", "digboi": "ডিগবৈ", "saraighat": "শৰাইঘাট", "arunachal": "অৰুণাচল", "nagaland": "নাগালেণ্ড", "manipur": "মণিপুৰ", "mizoram": "মিজোৰাম", "tripura": "ত্ৰিপুৰা", "sikkim": "ছিকিম", "india": "ইণ্ডিয়া",
    "bharat": "ভাৰত", "delhi": "দিল্লী", "mumbai": "মুম্বাই", "kolkata": "কলকাতা", "chennai": "চেন্নাই", "bengaluru": "বেংগালুৰু", "bangalore": "বাংগালোৰ", "karnataka": "কৰ্ণাটক", "bihu": "বিহু",
    # people and names
    "lachit": "লাচিত", "barphukan": "বৰফুকন", "borphukan": "বৰফুকন", "veer": "বীৰ", "bhupen": "ভূপেন", "hazarika": "হাজৰিকা", "bezbaroa": "বেজবৰুৱা", "bezbarua": "বেজবৰুৱা", "sankardev": "শংকৰদেৱ", "sankardeva": "শংকৰদেৱ",
    "jonaki": "জোনাকী", "rupahi": "ৰূপহী", "asha": "আশা", "arjun": "অৰ্জুন", "meera": "মীৰা", "robi": "ৰবি", "mina": "মিনা", "newton": "নিউটন", "einstein": "আইনষ্টাইন", "edison": "এডিচন", "faraday": "ফেৰাডে", "darwin": "ডাৰউইন",
    "galileo": "গেলিলিঅ'", "archimedes": "আৰ্কিমিডিছ", "raman": "ৰমণ", "bhabha": "ভাভা", "kalam": "কালাম", "sarabhai": "সাৰাভাই", "aryabhata": "আৰ্যভট্ট", "bose": "বসু", "gandhi": "গান্ধী", "nehru": "নেহৰু", "tata": "টাটা",
    "visvesvaraya": "বিশ্বেশ্বৰায়া", "chandrayaan": "চন্দ্ৰযান", "mangalyaan": "মংগলযান", "gaganyaan": "গগনযান", "isro": "ইছৰো", "nasa": "নাছা", "sharma": "শৰ্মা", "das": "দাস", "kumar": "কুমাৰ",
}
_AS = {k: unicodedata.normalize("NFC", v) for k, v in _AS.items()}


def _assamese(deva: str, english: bool) -> str:
    """The same sounds in Assamese letters, starting from the Hindi spelling."""
    s = unicodedata.normalize("NFD", deva)
    if english:  # gallery is গেলেৰী; the open "o" of "shop" is the vowel every consonant has; "s" is ছ
        s = re.sub("[\u0948\u0945]", "\u0947", s).replace("\u0949", "").replace("\u0911", "\u0905").replace("\u0910", "\u090f").replace("\u090d", "\u090f")
        s = re.sub("\u0938(?!\u094d)", "\u091b", s).replace("\u0936", "\u0936\u094d\u092c")
    s = re.sub("(?<=[\u0915\u0916\u0917\u091c\u092b])\u093c", "", s).replace("\u0901", "\u0902")
    s = re.sub("(?<![\u0900-\u097f])\u092f(?=\u0942)" if not english else "(?<![\u0900-\u097f])\u092f", "\u0907\u092f\u093c", s)
    for near, nasal in (("\u091f\u0920\u0921\u0922", "\u0923"), ("\u0924\u0925\u0926\u0927", "\u0928"), ("\u091a\u091b\u091c\u091d", "\u091e"), ("\u092a\u092b\u092c\u092d", "\u092e")):
        s = re.sub(f"\u0902(?=[{near}])", nasal + "\u094d", s)  # Assamese ং is only the "ng" sound
    s = re.sub("(?<=[\u0900-\u097f])(?<!\u094d)\u092f(?!\u093c)", "\u092f\u093c", s)
    odd = {"\u0930": "\u09f0", "\u0935": "\u09f1", "\u0933": "\u09b2", "\u0929": "\u09a8", "\u0931": "\u09f0", "\u0949": "\u09be", "\u0911": "\u0985", "\u0943": "\u09c3"}
    return unicodedata.normalize("NFC", "".join(odd.get(c, chr(ord(c) + 0x80) if "\u0900" <= c <= "\u097f" and c not in "\u0964\u0965" else c) for c in s))


# Indian words in Roman letters: aspirated and dental sounds, short "a", long last vowel
_I_CONS = {"sht": ("ष्ट", "ಷ್ಟ"), "shn": ("ष्ण", "ಷ್ಣ"), "ksh": ("क्ष", "ಕ್ಷ"), "chh": ("छ", "ಛ"), "kh": ("ख", "ಖ"), "gh": ("घ", "ಘ"), "ch": ("च", "ಚ"), "jh": ("झ", "ಝ"), "th": ("थ", "ತ"), "dh": ("ध", "ಧ"), "ph": ("फ", "ಫ"), "bh": ("भ", "ಭ"), "sh": ("श", "ಶ"), "jn": ("ज्ञ", "ಜ್ಞ"), "gy": ("ज्ञ", "ಜ್ಞ"),
           "tt": ("ट्ट", "ಟ್ಟ"), "dd": ("ड्ड", "ಡ್ಡ"), "k": ("क", "ಕ"), "g": ("ग", "ಗ"), "j": ("ज", "ಜ"), "t": ("त", "ತ"), "d": ("द", "ದ"), "n": ("न", "ನ"), "p": ("प", "ಪ"), "b": ("ब", "ಬ"), "m": ("म", "ಮ"), "y": ("य", "ಯ"), "r": ("र", "ರ"), "l": ("ल", "ಲ"),
           "v": ("व", "ವ"), "w": ("व", "ವ"), "s": ("स", "ಸ"), "h": ("ह", "ಹ"), "z": ("ज़", "ಜ"), "f": ("फ़", "ಫ"), "c": ("क", "ಕ"), "q": ("क", "ಕ"), "x": ("क्स", "ಕ್ಸ")}
_I_SHORT = {"e": "ಎೆ", "o": "ಒೊ"}  # Kannada has short ones too, mostly before two consonants
_I_VOW = {"aa": ("आा", "ಆಾ"), "ee": ("ईी", "ಈೀ"), "oo": ("ऊू", "ಊೂ"), "ai": ("ऐै", "ಐೈ"), "au": ("औौ", "ಔೌ"), "ou": ("औौ", "ಔೌ"), "a": ("अ", "ಅ"), "i": ("इि", "ಇಿ"), "u": ("उु", "ಉು"), "e": ("एे", "ಏೇ"), "o": ("ओो", "ಓೋ")}
_INDIAN = re.compile(r"bh|dh|kh|jh|ksh|chh|aa|shr|shw|sw[ae]|vy|^sri|(?:[aiu]|[aeiou]n|am|[aei]sh|[ai]r|[aiu]j|[aiu]l|ur|[ei]v|a[kv]|ik|ad)$")
_ENGLISH = re.compile(r"tion|ck|ough|igh|wh|[xq]|ea|ew|ow|(?:ing|er|ly|ss|gate|ton|ville|son|ford|burg|land|stein|man)$")


def _indian(w: str, ix: int) -> str:
    halant, dot = ("्", "ं") if ix == 0 else ("್", "ಂ")
    w = re.sub(r"^sh?ri(?=[a-z]{3})", "shree", w)
    w = re.sub(r"raja$", "raaja", re.sub(r"(?<!a)a(s|j|sh)$", r"aa\1", w))
    out, i, after = [], 0, False
    while i < len(w):
        s = next((w[i : i + n] for n in (3, 2, 1) if w[i : i + n] in _I_CONS or w[i : i + n] in _I_VOW), "")
        if not s:
            i += 1
            continue
        last = i + len(s) == len(w)
        if s in _I_VOW:
            size = len(s)
            if last and s == "a" and not re.search(r"(?:av|ak|pp|nn|yy|dev|raaj|dr|tr|shn)a$" if ix == 0 else r"(?:av|ak|pp|nn|mm|yy|dev|raaj|dr|tr|shn)a$", w):
                s = "aa"
            if last and s == "i" and ix == 0:
                s = "ee"
            v = _I_SHORT[s] if ix == 1 and s in _I_SHORT and re.match(r"[^aeiou]{2}", w[i + 1 :]) and not re.match(r"[bcdgjkpst]h[aeiou]", w[i + 1 :]) else _I_VOW[s][ix]
            out.append((v[1:] if after else v[0]) if len(v) > 1 else ("" if after else v))
            after = False
            i += size
            continue
        if s in ("n", "m") and w[i + 1 : i + 2] and (w[i + 1] in "kgcjtd" if s == "n" else w[i + 1] in "pb"):  # Nandi, Hampi
            out.append(dot)
            after = False
        elif s == "y" and last and after:
            out.append(_I_VOW["ee"][ix][1])
            after = False
        else:
            if after:
                out.append(halant)
            out.append(_I_CONS[s][ix])
            after = True
        i += len(s)
    if after and ix == 1:
        out.append(halant)
    return "".join(out)


# rule-based fallback for English: spelling -> sound units (longest first)
_CONS = {"sch": "sk", "tch": "c", "ch": "c", "sh": "S", "ph": "f", "th": "T", "gh": "g", "wh": "v", "ck": "k", "qu": "kv", "dge": "j", "ng": "N", "kn": "n", "wr": "r", "x": "ks",
         "b": "b", "c": "k", "d": "d", "f": "f", "g": "g", "h": "h", "j": "j", "k": "k", "l": "l", "m": "m", "n": "n", "p": "p", "q": "k", "r": "r", "s": "s", "t": "t", "v": "v", "w": "v", "z": "z"}
_VOW = {"tion": "SAn", "sion": "SAn", "ture": "cAr", "igh": "ai", "ough": "O", "eau": "O", "oo": "U", "ee": "I", "ea": "I", "ai": "E", "ay": "E", "oa": "O", "ou": "au", "ow": "O", "oi": "OY", "oy": "OY",
        "au": "o", "aw": "o", "ie": "I", "ei": "E", "ey": "I", "ue": "U", "ew": "yU", "ar": "Ar", "er": "ar", "ir": "ar", "or": "or", "ur": "ar", "a": "A", "e": "e", "i": "i", "o": "o", "u": "a", "y": "i"}

_IND = {
    "hi": ({"k": "क", "g": "ग", "N": "ंग", "c": "च", "j": "ज", "T": "थ", "t": "ट", "d": "ड", "n": "न", "p": "प", "f": "फ़", "b": "ब", "m": "म", "y": "य", "r": "र", "l": "ल", "v": "व", "S": "श", "s": "स", "h": "ह", "z": "ज़"},
           {"a": ("अ", ""), "A": ("ऐ", "ै"), "i": ("इ", "ि"), "I": ("ई", "ी"), "u": ("उ", "ु"), "U": ("ऊ", "ू"), "e": ("ए", "े"), "E": ("ए", "े"), "o": ("ऑ", "ॉ"), "O": ("ओ", "ो"), "ai": ("आइ", "ाइ"), "au": ("आउ", "ाउ"), "OY": ("ऑय", "ॉय")}, "्"),
    "kn": ({"k": "ಕ", "g": "ಗ", "N": "ಂಗ", "c": "ಚ", "j": "ಜ", "T": "ಥ", "t": "ಟ", "d": "ಡ", "n": "ನ", "p": "ಪ", "f": "ಫ", "b": "ಬ", "m": "ಮ", "y": "ಯ", "r": "ರ", "l": "ಲ", "v": "ವ", "S": "ಶ", "s": "ಸ", "h": "ಹ", "z": "ಜ"},
           {"a": ("ಅ", ""), "A": ("ಆ", "ಾ"), "i": ("ಇ", "ಿ"), "I": ("ಈ", "ೀ"), "u": ("ಉ", "ು"), "U": ("ಊ", "ೂ"), "e": ("ಎ", "ೆ"), "E": ("ಏ", "ೇ"), "o": ("ಆ", "ಾ"), "O": ("ಓ", "ೋ"), "ai": ("ಐ", "ೈ"), "au": ("ಔ", "ೌ"), "OY": ("ಆಯ್", "ಾಯ್")}, "್"),
}


def _sounds(w: str) -> list[str]:
    w = re.sub(r"(.)\1", r"\1", w) if not re.search(r"oo|ee", w) else re.sub(r"([^oe])\1", r"\1", w)
    silent_e = bool(re.search(r"[aeiou][^aeiou\W]e$", w))
    if silent_e:
        long = {"a": "E", "e": "I", "i": "ai", "o": "O", "u": "yU"}
        w = w[:-1]
    out: list[str] = []
    i = 0
    while i < len(w):
        if silent_e and i == len(w) - 2 and w[i] in "aeiou":
            v = long[w[i]]
            out += ["y", "U"] if v == "yU" else [v]
            i += 1
            continue
        for n in (4, 3, 2, 1):
            s = w[i : i + n]
            if len(s) < n:
                continue
            if s in ("c", "sc") and w[i + n : i + n + 1] in ("e", "i", "y") and w[i + n : i + n + 1]:
                out.append("s")
                break
            if s == "g" and w[i + 1 : i + 2] in ("e", "i", "y") and w[i + 1 : i + 2] and i:
                out.append("j")
                break
            if s == "y" and i == 0:
                out.append("y")
                break
            if s == "o" and i == len(w) - 1:
                out.append("O")
                break
            if s in _VOW and (s[-1] != "r" or w[i + n : i + n + 1] not in tuple("aeiou") or not w[i + n : i + n + 1]):
                v = _VOW[s]
                out += [v] if v in ("ai", "au", "OY") else list(v)
                break
            if s in _CONS:
                out += list(_CONS[s])
                break
        else:
            n = 1
        i += n
    return out


@lru_cache(maxsize=4096)
def latin_to_indic(word: str, lang: str) -> str:
    key = word.lower().replace("’", "'")
    base = key.removesuffix("'s")
    if len(base) == 1 and base.isascii() and base.isalpha():  # an initial, as in M. Visvesvaraya
        return LETTERS[lang][ord(base) - 97]
    if lang == "as":
        if base in _AS:
            return _AS[base]
        deva = latin_to_indic(word, "hi")
        plain = re.sub(r"[^a-z]", "", base)
        return _assamese(deva, base in _KNOWN or bool(_ENGLISH.search(plain)) or not _INDIAN.search(plain) and base not in _NAMES)
    ix = {"hi": 0, "kn": 1}[lang]
    if found := _KNOWN.get(base) or _NAMES.get(base):
        return found[ix]
    if not base or not base[0].isalpha():
        return word
    plain = re.sub(r"ow(?=[mdr](?:y?a|i))", "au", re.sub(r"[^a-z]", "", base))
    if _INDIAN.search(plain) and not _ENGLISH.search(plain) and plain not in common_words():
        return _indian(plain, ix) or word
    cons, vow, halant = _IND[lang]
    out, after_cons = [], False
    sounds = _sounds(re.sub(r"[^a-z]", "", base))
    for s, then in zip(sounds, [*sounds[1:], ""], strict=True):
        if out and not after_cons and then and ((s == "n" and then in "kgcjtdT") or (s == "m" and then in "pb")):
            out.append({"hi": "ं", "kn": "ಂ"}[lang])
        elif s in vow:
            full, sign = vow[s]
            out.append(sign if after_cons else full)
            after_cons = False
        elif s in cons:
            if after_cons and s != "N":
                out.append(halant)
            out.append(cons[s])
            after_cons = True
    if after_cons and lang == "kn":
        out.append(halant)
    return "".join(out) or word


def spell_name(name: str, lang: str) -> str:
    """The avatar's name in the visitor's script: Asha becomes आशा, ಆಶಾ or আশা. The curator can write it differently."""
    if lang not in _IND and lang != "as":
        return name
    return re.sub(r"[A-Za-z][A-Za-z'’]*\.?", lambda m: latin_to_indic(m[0].rstrip("."), lang), name)


def name_in(avatar: dict, lang: str) -> str:
    return (avatar.get("names") or {}).get(lang) or spell_name(avatar["name"], lang)
