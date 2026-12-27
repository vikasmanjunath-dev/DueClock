"""Buyer-page and WhatsApp-template text in English, Hindi and Kannada.

IMPORTANT: the Hindi and Kannada text was DRAFTED BY THE SOFTWARE AUTHOR, not by a native-speaking professional. It must be reviewed
by a native speaker (and, for the tax and MSMED sentences, by the CA reviewer) before it is shown to customers or submitted to Meta.
``REVIEWED_LANGUAGES`` lists the languages signed off; until a language is in it the owner screen marks it 'draft'.
"""
from __future__ import annotations

from typing import Dict, Tuple

LANGS = ("en", "hi", "kn")
LANG_NAMES = {"en": "English", "hi": "हिन्दी", "kn": "ಕನ್ನಡ"}
REVIEWED_LANGUAGES: Tuple[str, ...] = ("en",)          # add "hi" / "kn" only after native-speaker review

MONTHS = {
    "en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
    "hi": ("जन॰", "फ़र॰", "मार्च", "अप्रैल", "मई", "जून", "जुला॰", "अग॰", "सित॰", "अक्टू॰", "नव॰", "दिस॰"),
    "kn": ("ಜನ", "ಫೆಬ್ರ", "ಮಾರ್ಚ್", "ಏಪ್ರಿ", "ಮೇ", "ಜೂನ್", "ಜುಲೈ", "ಆಗ", "ಸೆಪ್ಟೆಂ", "ಅಕ್ಟೋ", "ನವೆಂ", "ಡಿಸೆಂ"),
}

# key -> (en, hi, kn). {placeholders} are filled with str.format; every language must use the same placeholders (tested).
_S: Dict[str, Tuple[str, str, str]] = {
    "priv_link": ("Privacy and your data", "गोपनीयता और आपका डेटा", "ಗೌಪ್ಯತೆ ಮತ್ತು ನಿಮ್ಮ ಡೇಟಾ"),
    "priv_h": ("Your data and your choices", "आपका डेटा और आपके विकल्प", "ನಿಮ್ಮ ಡೇಟಾ ಮತ್ತು ನಿಮ್ಮ ಆಯ್ಕೆಗಳು"),
    "priv_intro": ("{seller} keeps your contact details to remind you about unpaid invoices. You can ask what is held, ask for a correction, stop the reminders, or ask for your details to be erased. The supplier must keep invoice records the law requires.", "{seller} बकाया इनवॉइस की याद दिलाने के लिए आपका संपर्क विवरण रखता है। आप पूछ सकते हैं कि क्या रखा गया है, सुधार माँग सकते हैं, याद दिलाना बंद करवा सकते हैं, या विवरण मिटाने को कह सकते हैं। कानून द्वारा आवश्यक इनवॉइस रिकॉर्ड आपूर्तिकर्ता को रखने होते हैं।", "{seller} ಪಾವತಿಯಾಗದ ಇನ್‌ವಾಯ್ಸ್‌ಗಳ ಜ್ಞಾಪನೆ ಕಳುಹಿಸಲು ನಿಮ್ಮ ಸಂಪರ್ಕ ವಿವರಗಳನ್ನು ಇಟ್ಟುಕೊಳ್ಳುತ್ತಾರೆ. ನೀವು ಏನು ಇಟ್ಟುಕೊಳ್ಳಲಾಗಿದೆ ಎಂದು ಕೇಳಬಹುದು, ತಿದ್ದುಪಡಿ ಕೇಳಬಹುದು, ಜ್ಞಾಪನೆಗಳನ್ನು ನಿಲ್ಲಿಸಬಹುದು ಅಥವಾ ವಿವರಗಳನ್ನು ಅಳಿಸಲು ಕೇಳಬಹುದು. ಕಾನೂನಿನ ಪ್ರಕಾರ ಅಗತ್ಯವಿರುವ ಇನ್‌ವಾಯ್ಸ್ ದಾಖಲೆಗಳನ್ನು ಪೂರೈಕೆದಾರರು ಇಟ್ಟುಕೊಳ್ಳಬೇಕು."),
    "priv_access": ("Show me what is held about me", "मेरे बारे में क्या रखा गया है, दिखाएँ", "ನನ್ನ ಬಗ್ಗೆ ಏನು ಇಟ್ಟುಕೊಳ್ಳಲಾಗಿದೆ ತೋರಿಸಿ"),
    "priv_correction": ("Correct my details", "मेरे विवरण सुधारें", "ನನ್ನ ವಿವರಗಳನ್ನು ತಿದ್ದಿ"),
    "priv_erasure": ("Erase my personal details", "मेरे व्यक्तिगत विवरण मिटाएँ", "ನನ್ನ ವೈಯಕ್ತಿಕ ವಿವರಗಳನ್ನು ಅಳಿಸಿ"),
    "priv_withdraw": ("Stop all reminders to me", "मुझे सभी अनुस्मारक भेजना बंद करें", "ನನಗೆ ಎಲ್ಲಾ ಜ್ಞಾಪನೆಗಳನ್ನು ನಿಲ್ಲಿಸಿ"),
    "priv_note": ("Anything to add? (optional)", "कुछ जोड़ना है? (वैकल्पिक)", "ಏನಾದರೂ ಸೇರಿಸಬೇಕೇ? (ಐಚ್ಛಿಕ)"),
    "priv_btn": ("Send request", "अनुरोध भेजें", "ಕೋರಿಕೆ ಕಳುಹಿಸಿ"),
    "priv_verify_h": ("Confirm it is you", "पुष्टि करें कि यह आप हैं", "ಇದು ನೀವೇ ಎಂದು ಖಚಿತಪಡಿಸಿ"),
    "priv_verify_b": ("We sent a 6-digit code to the phone ending {last4}. Type it here so the supplier knows the request is yours. You can skip this; the supplier may then check with you another way.", "हमने {last4} पर समाप्त होने वाले फ़ोन पर 6 अंकों का कोड भेजा है। इसे यहाँ लिखें ताकि आपूर्तिकर्ता जान सके कि अनुरोध आपका है। आप इसे छोड़ सकते हैं; तब आपूर्तिकर्ता किसी और तरीके से आपसे पुष्टि कर सकता है।", "{last4} ಕೊನೆಯ ಅಂಕೆಗಳ ಫೋನ್‌ಗೆ 6 ಅಂಕೆಯ ಕೋಡ್ ಕಳುಹಿಸಿದ್ದೇವೆ. ವಿನಂತಿ ನಿಮ್ಮದೇ ಎಂದು ಪೂರೈಕೆದಾರರಿಗೆ ತಿಳಿಯಲು ಅದನ್ನು ಇಲ್ಲಿ ಬರೆಯಿರಿ. ನೀವು ಇದನ್ನು ಬಿಡಬಹುದು; ಆಗ ಪೂರೈಕೆದಾರರು ಬೇರೆ ರೀತಿಯಲ್ಲಿ ನಿಮ್ಮೊಂದಿಗೆ ಖಚಿತಪಡಿಸಿಕೊಳ್ಳಬಹುದು."),
    "priv_code_label": ("Code", "कोड", "ಕೋಡ್"),
    "priv_verify_btn": ("Confirm", "पुष्टि करें", "ದೃಢೀಕರಿಸಿ"),
    "priv_resend_btn": ("Send a new code", "नया कोड भेजें", "ಹೊಸ ಕೋಡ್ ಕಳುಹಿಸಿ"),
    "priv_skip": ("Skip", "छोड़ें", "ಬಿಡಿ"),
    "priv_code_bad": ("That code is not right or has expired. You can ask for a new one.", "यह कोड सही नहीं है या समाप्त हो गया है। आप नया कोड मँगा सकते हैं।", "ಆ ಕೋಡ್ ಸರಿಯಿಲ್ಲ ಅಥವಾ ಅದರ ಅವಧಿ ಮುಗಿದಿದೆ. ನೀವು ಹೊಸದನ್ನು ಕೇಳಬಹುದು."),
    "n_priv_verified": ("Thank you. Your request is confirmed as coming from you; the supplier has 30 days to answer.", "धन्यवाद। आपका अनुरोध आपकी ओर से होने की पुष्टि हो गई है; आपूर्तिकर्ता के पास उत्तर देने के लिए 30 दिन हैं।", "ಧನ್ಯವಾದಗಳು. ನಿಮ್ಮ ವಿನಂತಿ ನಿಮ್ಮಿಂದಲೇ ಬಂದಿದೆ ಎಂದು ದೃಢಪಟ್ಟಿದೆ; ಪೂರೈಕೆದಾರರಿಗೆ ಉತ್ತರಿಸಲು 30 ದಿನಗಳಿವೆ."),
    "n_priv": ("Thank you. Your request was recorded and the supplier has 30 days to answer.", "धन्यवाद। आपका अनुरोध दर्ज हो गया है और आपूर्तिकर्ता के पास उत्तर देने के लिए 30 दिन हैं।", "ಧನ್ಯವಾದ. ನಿಮ್ಮ ಕೋರಿಕೆ ದಾಖಲಾಗಿದೆ; ಉತ್ತರಿಸಲು ಪೂರೈಕೆದಾರರಿಗೆ 30 ದಿನಗಳಿವೆ."),
    "n_priv_withdraw": ("Done. No more reminders will be sent to you.", "हो गया। अब आपको कोई याद दिलाने वाला संदेश नहीं भेजा जाएगा।", "ಆಯಿತು. ಇನ್ನು ನಿಮಗೆ ಜ್ಞಾಪನೆ ಸಂದೇಶಗಳನ್ನು ಕಳುಹಿಸಲಾಗುವುದಿಲ್ಲ."),
    "recv_h": ("Goods received", "माल प्राप्त हुआ", "ಸರಕು ಸ್ವೀಕರಿಸಲಾಗಿದೆ"),
    "recv_label": ("Date you received the goods", "माल मिलने की तारीख", "ಸರಕು ಸಿಕ್ಕ ದಿನಾಂಕ"),
    "recv_btn": ("Confirm receipt", "प्राप्ति की पुष्टि करें", "ಸ್ವೀಕೃತಿ ದೃಢೀಕರಿಸಿ"),
    "recv_told": ("You confirmed receipt on {date}.", "आपने {date} को माल मिलने की पुष्टि की है।", "ನೀವು {date} ರಂದು ಸ್ವೀಕೃತಿ ದೃಢೀಕರಿಸಿದ್ದೀರಿ."),
    "n_received": ("Thank you. Your confirmation has been sent to the supplier.", "धन्यवाद। आपकी पुष्टि आपूर्तिकर्ता को भेज दी गई है।", "ಧನ್ಯವಾದ. ನಿಮ್ಮ ದೃಢೀಕರಣವನ್ನು ಪೂರೈಕೆದಾರರಿಗೆ ಕಳುಹಿಸಲಾಗಿದೆ."),
    "bad_recv": ("Please choose a date that is today or earlier and not before the invoice date.", "कृपया आज या उससे पहले की तारीख चुनें, जो इनवॉइस की तारीख से पहले की न हो।", "ದಯವಿಟ್ಟು ಇಂದು ಅಥವಾ ಅದಕ್ಕಿಂತ ಹಿಂದಿನ, ಇನ್‌ವಾಯ್ಸ್ ದಿನಾಂಕಕ್ಕಿಂತ ಮುಂಚೆ ಅಲ್ಲದ ದಿನಾಂಕ ಆಯ್ಕೆಮಾಡಿ."),
    "stmt_h": ("Statement of account", "खाते का विवरण", "ಖಾತೆಯ ವಿವರ"),
    "stmt_link": ("See all invoices from this supplier", "इस आपूर्तिकर्ता के सभी इनवॉइस देखें", "ಈ ಪೂರೈಕೆದಾರರ ಎಲ್ಲಾ ಇನ್‌ವಾಯ್ಸ್‌ಗಳನ್ನು ನೋಡಿ"),
    "stmt_inv": ("Invoice", "इनवॉइस", "ಇನ್‌ವಾಯ್ಸ್"), "stmt_date": ("Date", "तारीख", "ದಿನಾಂಕ"), "stmt_due": ("Due", "देय तारीख", "ಗಡುವು ದಿನಾಂಕ"),
    "stmt_out": ("Outstanding", "बकाया", "ಬಾಕಿ"), "stmt_status": ("Status", "स्थिति", "ಸ್ಥಿತಿ"),
    "stmt_total": ("Total outstanding", "कुल बकाया", "ಒಟ್ಟು ಬಾಕಿ"), "stmt_csv": ("Download as CSV", "CSV के रूप में डाउनलोड करें", "CSV ಆಗಿ ಡೌನ್‌ಲೋಡ್ ಮಾಡಿ"),
    "stmt_back": ("Back to the invoice", "इनवॉइस पर वापस जाएँ", "ಇನ್‌ವಾಯ್ಸ್‌ಗೆ ಹಿಂತಿರುಗಿ"),
    "st_open": ("Open", "बाकी", "ಬಾಕಿ ಇದೆ"), "st_over": ("Overdue {n} days", "{n} दिन देर से", "{n} ದಿನ ತಡ"), "st_paid": ("Paid", "चुकता", "ಪಾವತಿಸಲಾಗಿದೆ"), "st_disp": ("Disputed", "विवादित", "ವಿವಾದಿತ"),
    "recon_h": ("Something does not match your records?", "आपके रिकॉर्ड से कुछ मेल नहीं खाता?", "ನಿಮ್ಮ ದಾಖಲೆಗಳಿಗೆ ಏನಾದರೂ ಹೊಂದಿಕೆಯಾಗುತ್ತಿಲ್ಲವೇ?"),
    "recon_label": ("What is different? (optional)", "क्या अलग है? (वैकल्पिक)", "ಏನು ಬೇರೆಯಾಗಿದೆ? (ಐಚ್ಛಿಕ)"),
    "recon_btn": ("Tell the supplier", "आपूर्तिकर्ता को बताएँ", "ಪೂರೈಕೆದಾರರಿಗೆ ತಿಳಿಸಿ"),
    "n_recon": ("Thank you. The supplier has been told.", "धन्यवाद। आपूर्तिकर्ता को बता दिया गया है।", "ಧನ್ಯವಾದ. ಪೂರೈಕೆದಾರರಿಗೆ ತಿಳಿಸಲಾಗಿದೆ."),
    "scan_note": ("Or scan this code with any UPI app.", "या किसी भी UPI ऐप से यह कोड स्कैन करें।", "ಅಥವಾ ಯಾವುದೇ UPI ಆ್ಯಪ್‌ನಿಂದ ಈ ಕೋಡ್ ಸ್ಕ್ಯಾನ್ ಮಾಡಿ."),
    "title": ("Invoice {inv} from {seller}", "{seller} का इनवॉइस {inv}", "{seller} ಅವರ ಇನ್‌ವಾಯ್ಸ್ {inv}"),
    "settled_h": ("This invoice has been settled", "यह इनवॉइस चुकता हो चुका है", "ಈ ಇನ್‌ವಾಯ್ಸ್ ಪಾವತಿಯಾಗಿದೆ"),
    "settled_b": ("Thank you. No further action is needed.", "धन्यवाद। आगे कुछ करने की आवश्यकता नहीं है।", "ಧನ್ಯವಾದಗಳು. ಇನ್ನೇನೂ ಮಾಡುವ ಅಗತ್ಯವಿಲ್ಲ."),
    "overdue_1": ("Was due on {due} ({n} day overdue)", "{due} को देय था ({n} दिन विलंबित)", "{due} ರಂದು ಪಾವತಿಸಬೇಕಿತ್ತು ({n} ದಿನ ತಡ)"),
    "overdue_n": ("Was due on {due} ({n} days overdue)", "{due} को देय था ({n} दिन विलंबित)", "{due} ರಂದು ಪಾವತಿಸಬೇಕಿತ್ತು ({n} ದಿನ ತಡ)"),
    "today": ("Due today ({due})", "आज देय है ({due})", "ಇಂದು ಪಾವತಿಸಬೇಕು ({due})"),
    "future_1": ("Due on {due} (in {n} day)", "{due} को देय ({n} दिन में)", "{due} ರಂದು ಪಾವತಿಸಬೇಕು ({n} ದಿನದಲ್ಲಿ)"),
    "future_n": ("Due on {due} (in {n} days)", "{due} को देय ({n} दिन में)", "{due} ರಂದು ಪಾವತಿಸಬೇಕು ({n} ದಿನಗಳಲ್ಲಿ)"),
    "r_supplier": ("Supplier", "आपूर्तिकर्ता", "ಪೂರೈಕೆದಾರರು"),
    "r_number": ("Invoice number", "इनवॉइस संख्या", "ಇನ್‌ವಾಯ್ಸ್ ಸಂಖ್ಯೆ"),
    "r_date": ("Invoice date", "इनवॉइस की तारीख", "ಇನ್‌ವಾಯ್ಸ್ ದಿನಾಂಕ"),
    "r_amount": ("Invoice amount", "इनवॉइस राशि", "ಇನ್‌ವಾಯ್ಸ್ ಮೊತ್ತ"),
    "r_balance": ("Balance due", "बकाया राशि", "ಬಾಕಿ ಮೊತ್ತ"),
    "tax_h": ("Your tax position", "आपकी कर स्थिति", "ನಿಮ್ಮ ತೆರಿಗೆ ಸ್ಥಿತಿ"),
    "tax_over": ("This bill is past its statutory payment limit. If it is still unpaid on 31 March {year}, it may not be deductible in {fy}. Please check with your CA.",
                 "यह बिल वैधानिक भुगतान सीमा पार कर चुका है। यदि यह 31 मार्च {year} तक भी अदा नहीं हुआ, तो संभव है कि {fy} में इस पर कटौती न मिले। कृपया अपने सीए से परामर्श करें।",
                 "ಈ ಬಿಲ್ ಕಾನೂನುಬದ್ಧ ಪಾವತಿ ಮಿತಿಯನ್ನು ಮೀರಿದೆ. 31 ಮಾರ್ಚ್ {year} ರಂದು ಇನ್ನೂ ಪಾವತಿಯಾಗದಿದ್ದರೆ, ಇದು {fy} ರಲ್ಲಿ ಕಡಿತಕ್ಕೆ ಅರ್ಹವಾಗದಿರಬಹುದು. ದಯವಿಟ್ಟು ನಿಮ್ಮ ಸಿಎ ಅವರನ್ನು ಸಂಪರ್ಕಿಸಿ."),
    "tax_past": ("This bill is past its statutory payment limit and had not been paid by 31 March {year}, so it may not be deductible in {fy}; it may become deductible in the year you pay. Please check with your CA.",
                 "यह बिल वैधानिक भुगतान सीमा पार कर चुका है और 31 मार्च {year} तक अदा नहीं हुआ था, इसलिए संभव है कि {fy} में इस पर कटौती न मिले; जिस वर्ष आप भुगतान करें, उस वर्ष यह कटौती योग्य हो सकता है। कृपया अपने सीए से परामर्श करें।",
                 "ಈ ಬಿಲ್ ಕಾನೂನುಬದ್ಧ ಪಾವತಿ ಮಿತಿಯನ್ನು ಮೀರಿದೆ ಮತ್ತು 31 ಮಾರ್ಚ್ {year} ರೊಳಗೆ ಪಾವತಿಯಾಗಿರಲಿಲ್ಲ, ಆದ್ದರಿಂದ ಇದು {fy} ರಲ್ಲಿ ಕಡಿತಕ್ಕೆ ಅರ್ಹವಾಗದಿರಬಹುದು; ನೀವು ಪಾವತಿಸುವ ವರ್ಷದಲ್ಲಿ ಇದು ಕಡಿತಕ್ಕೆ ಅರ್ಹವಾಗಬಹುದು. ದಯವಿಟ್ಟು ನಿಮ್ಮ ಸಿಎ ಅವರನ್ನು ಸಂಪರ್ಕಿಸಿ."),
    "tax_future": ("If this bill is unpaid after {due}, it may not be deductible in {fy}. Please check with your CA.",
                   "यदि यह बिल {due} के बाद भी अदा नहीं हुआ, तो संभव है कि {fy} में इस पर कटौती न मिले। कृपया अपने सीए से परामर्श करें।",
                   "ಈ ಬಿಲ್ {due} ನಂತರವೂ ಪಾವತಿಯಾಗದಿದ್ದರೆ, ಇದು {fy} ರಲ್ಲಿ ಕಡಿತಕ್ಕೆ ಅರ್ಹವಾಗದಿರಬಹುದು. ದಯವಿಟ್ಟು ನಿಮ್ಮ ಸಿಎ ಅವರನ್ನು ಸಂಪರ್ಕಿಸಿ."),
    "interest": ("Interest under the MSMED Act, as computed today: {amt}.", "MSMED अधिनियम के अंतर्गत आज तक की गणना के अनुसार ब्याज: {amt}।", "MSMED ಕಾಯ್ದೆಯಡಿ ಇಂದಿನವರೆಗೆ ಲೆಕ್ಕಹಾಕಿದ ಬಡ್ಡಿ: {amt}."),
    "tax_note": ("Computed for your CA to review. This is not legal advice.", "आपके सीए की समीक्षा के लिए गणना की गई। यह कानूनी सलाह नहीं है।", "ನಿಮ್ಮ ಸಿಎ ಪರಿಶೀಲನೆಗಾಗಿ ಲೆಕ್ಕಹಾಕಲಾಗಿದೆ. ಇದು ಕಾನೂನು ಸಲಹೆಯಲ್ಲ."),
    "pay_h": ("Pay", "भुगतान करें", "ಪಾವತಿಸಿ"),
    "pay_btn": ("Pay {amt} by UPI", "UPI से {amt} चुकाएँ", "UPI ಮೂಲಕ {amt} ಪಾವತಿಸಿ"),
    "pay_note": ("Opens your UPI app. The payment goes straight to {seller} ({vpa}). DueClock never holds your money.",
                 "आपका UPI ऐप खुलेगा। भुगतान सीधे {seller} ({vpa}) को जाएगा। DueClock आपका पैसा कभी अपने पास नहीं रखता।",
                 "ನಿಮ್ಮ UPI ಆ್ಯಪ್ ತೆರೆಯುತ್ತದೆ. ಹಣ ನೇರವಾಗಿ {seller} ({vpa}) ಅವರಿಗೆ ಹೋಗುತ್ತದೆ. DueClock ನಿಮ್ಮ ಹಣವನ್ನು ಎಂದಿಗೂ ಇಟ್ಟುಕೊಳ್ಳುವುದಿಲ್ಲ."),
    "pay_ask": ("Please ask {seller} for their payment details.", "कृपया {seller} से उनके भुगतान विवरण पूछें।", "ದಯವಿಟ್ಟು {seller} ಅವರಿಂದ ಪಾವತಿ ವಿವರಗಳನ್ನು ಕೇಳಿ."),
    "disputed": ("A dispute has been raised on this invoice. The supplier will contact you.", "इस इनवॉइस पर विवाद दर्ज किया गया है। आपूर्तिकर्ता आपसे संपर्क करेगा।", "ಈ ಇನ್‌ವಾಯ್ಸ್‌ಗೆ ವಿವಾದ ದಾಖಲಾಗಿದೆ. ಪೂರೈಕೆದಾರರು ನಿಮ್ಮನ್ನು ಸಂಪರ್ಕಿಸುತ್ತಾರೆ."),
    "promise_h": ("I will pay on a date", "मैं एक तारीख को भुगतान करूँगा", "ನಾನು ಒಂದು ದಿನಾಂಕದಂದು ಪಾವತಿಸುತ್ತೇನೆ"),
    "promise_told": ("You told us you will pay on {date}.", "आपने बताया है कि आप {date} को भुगतान करेंगे।", "ನೀವು {date} ರಂದು ಪಾವತಿಸುವುದಾಗಿ ತಿಳಿಸಿದ್ದೀರಿ."),
    "promise_label": ("Date you will pay", "भुगतान की तारीख", "ಪಾವತಿ ದಿನಾಂಕ"),
    "promise_btn": ("Confirm this date", "यह तारीख पक्की करें", "ಈ ದಿನಾಂಕವನ್ನು ದೃಢೀಕರಿಸಿ"),
    "dispute_status": ("You raised this on {date} (reason: {reason}). Reminders are paused until the supplier closes it.", "आपने यह {date} को दर्ज किया (कारण: {reason})। आपूर्तिकर्ता के बंद करने तक अनुस्मारक रुके हैं।", "ನೀವು ಇದನ್ನು {date} ರಂದು ದಾಖಲಿಸಿದ್ದೀರಿ (ಕಾರಣ: {reason}). ಪೂರೈಕೆದಾರರು ಮುಚ್ಚುವವರೆಗೆ ಜ್ಞಾಪನೆಗಳನ್ನು ನಿಲ್ಲಿಸಲಾಗಿದೆ."),
    "dispute_closed": ("The dispute you raised was closed by the supplier on {date}. If it is not settled, you can raise a new one below.", "आपके द्वारा दर्ज विवाद आपूर्तिकर्ता ने {date} को बंद किया। यदि समाधान नहीं हुआ है तो नीचे नया विवाद दर्ज करें।", "ನೀವು ದಾಖಲಿಸಿದ ವಿವಾದವನ್ನು ಪೂರೈಕೆದಾರರು {date} ರಂದು ಮುಚ್ಚಿದ್ದಾರೆ. ಪರಿಹಾರವಾಗದಿದ್ದರೆ ಕೆಳಗೆ ಹೊಸದನ್ನು ದಾಖಲಿಸಿ."),
    "dfile_h": ("Add a photo or paper for the supplier", "आपूर्तिकर्ता के लिए फोटो या कागज़ जोड़ें", "ಪೂರೈಕೆದಾರರಿಗಾಗಿ ಫೋಟೋ ಅಥವಾ ಕಾಗದ ಸೇರಿಸಿ"),
    "dfile_label": ("File (PDF, photo or text; up to 2 MB; at most 3 files)", "फ़ाइल (PDF, फोटो या टेक्स्ट; 2 MB तक; अधिकतम 3 फ़ाइलें)", "ಫೈಲ್ (PDF, ಫೋಟೋ ಅಥವಾ ಪಠ್ಯ; 2 MB ವರೆಗೆ; ಗರಿಷ್ಠ 3 ಫೈಲ್‌ಗಳು)"),
    "dfile_btn": ("Send the file", "फ़ाइल भेजें", "ಫೈಲ್ ಕಳುಹಿಸಿ"),
    "dfile_bad_t": ("We could not take that file", "हम वह फ़ाइल नहीं ले सके", "ನಮಗೆ ಆ ಫೈಲ್ ತೆಗೆದುಕೊಳ್ಳಲಾಗಲಿಲ್ಲ"),
    "dfile_bad_b": ("Use a PDF, PNG, JPG, WebP or text file of up to 2 MB. You can add at most 3 files.", "2 MB तक की PDF, PNG, JPG, WebP या टेक्स्ट फ़ाइल दें। अधिकतम 3 फ़ाइलें जोड़ सकते हैं।", "2 MB ವರೆಗಿನ PDF, PNG, JPG, WebP ಅಥವಾ ಪಠ್ಯ ಫೈಲ್ ಬಳಸಿ. ಗರಿಷ್ಠ 3 ಫೈಲ್‌ಗಳನ್ನು ಸೇರಿಸಬಹುದು."),
    "n_dispute_file": ("Thank you. The supplier will see your file.", "धन्यवाद। आपूर्तिकर्ता आपकी फ़ाइल देखेगा।", "ಧನ್ಯವಾದಗಳು. ಪೂರೈಕೆದಾರರು ನಿಮ್ಮ ಫೈಲ್ ನೋಡುತ್ತಾರೆ."),
    "out_paid": ("Result: recorded as paid.", "परिणाम: भुगतान हो चुका दर्ज किया गया।", "ಫಲಿತಾಂಶ: ಪಾವತಿಯಾಗಿದೆ ಎಂದು ದಾಖಲಿಸಲಾಗಿದೆ."),
    "out_credit_note": ("Result: settled by a credit note.", "परिणाम: क्रेडिट नोट से निपटाया गया।", "ಫಲಿತಾಂಶ: ಕ್ರೆಡಿಟ್ ನೋಟ್ ಮೂಲಕ ಇತ್ಯರ್ಥವಾಗಿದೆ."),
    "out_part_settled": ("Result: settled for a lower amount.", "परिणाम: कम राशि पर निपटाया गया।", "ಫಲಿತಾಂಶ: ಕಡಿಮೆ ಮೊತ್ತಕ್ಕೆ ಇತ್ಯರ್ಥವಾಗಿದೆ."),
    "out_withdrawn": ("Result: the dispute was withdrawn.", "परिणाम: विवाद वापस ले लिया गया।", "ಫಲಿತಾಂಶ: ವಿವಾದವನ್ನು ಹಿಂಪಡೆಯಲಾಗಿದೆ."),
    "out_not_valid": ("Result: the supplier reviewed it and did not accept it. The invoice stands as issued.", "परिणाम: आपूर्तिकर्ता ने समीक्षा की और इसे स्वीकार नहीं किया। इनवॉइस जैसा जारी हुआ था वैसा ही रहेगा।", "ಫಲಿತಾಂಶ: ಪೂರೈಕೆದಾರರು ಪರಿಶೀಲಿಸಿ ಇದನ್ನು ಒಪ್ಪಲಿಲ್ಲ. ಇನ್‌ವಾಯ್ಸ್ ನೀಡಿದಂತೆಯೇ ಉಳಿಯುತ್ತದೆ."),
    "supplier_says": ("The supplier wrote: {text}", "आपूर्तिकर्ता ने लिखा: {text}", "ಪೂರೈಕೆದಾರರು ಬರೆದಿದ್ದಾರೆ: {text}"),
    "dispute_h": ("There is a problem with this invoice", "इस इनवॉइस में समस्या है", "ಈ ಇನ್‌ವಾಯ್ಸ್‌ನಲ್ಲಿ ಸಮಸ್ಯೆ ಇದೆ"),
    "dispute_q": ("What is the problem?", "समस्या क्या है?", "ಸಮಸ್ಯೆ ಏನು?"),
    "dispute_notes": ("Details (optional)", "विवरण (वैकल्पिक)", "ವಿವರಗಳು (ಐಚ್ಛಿಕ)"),
    "dispute_btn": ("Tell the supplier", "आपूर्तिकर्ता को बताएँ", "ಪೂರೈಕೆದಾರರಿಗೆ ತಿಳಿಸಿ"),
    "scan_h": ("Check your own payables", "अपने देय बिल जाँचें", "ನಿಮ್ಮ ಬಾಕಿ ಬಿಲ್‌ಗಳನ್ನು ಪರಿಶೀಲಿಸಿ"),
    "scan_b": ("See which of your vendor bills may be past the statutory limit. Free.", "देखें कि आपके कौन-से विक्रेता बिल वैधानिक सीमा पार कर चुके हो सकते हैं। निःशुल्क।", "ನಿಮ್ಮ ಯಾವ ಪೂರೈಕೆದಾರರ ಬಿಲ್‌ಗಳು ಕಾನೂನುಬದ್ಧ ಮಿತಿ ಮೀರಿರಬಹುದು ಎಂದು ನೋಡಿ. ಉಚಿತ."),
    "scan_btn": ("Check my exposure", "मेरा जोखिम जाँचें", "ನನ್ನ ಅಪಾಯವನ್ನು ಪರಿಶೀಲಿಸಿ"),
    "footer": ("Sent on behalf of {seller} using DueClock. This page records that you opened it and any date or dispute you submit, only to help {seller} get paid correctly. {privacy} · Questions or deletion requests: {email}",
               "यह {seller} की ओर से DueClock के माध्यम से भेजा गया है। यह पृष्ठ आपके इसे खोलने को और आपकी दी हुई किसी भी तारीख या विवाद को दर्ज करता है, केवल इसलिए कि {seller} को सही भुगतान मिलने में मदद हो। {privacy} · प्रश्न या हटाने के अनुरोध: {email}",
               "ಇದನ್ನು {seller} ಅವರ ಪರವಾಗಿ DueClock ಮೂಲಕ ಕಳುಹಿಸಲಾಗಿದೆ. ನೀವು ಈ ಪುಟವನ್ನು ತೆರೆದಿರುವುದನ್ನು ಮತ್ತು ನೀವು ಸಲ್ಲಿಸುವ ಯಾವುದೇ ದಿನಾಂಕ ಅಥವಾ ವಿವಾದವನ್ನು ಈ ಪುಟ ದಾಖಲಿಸುತ್ತದೆ; {seller} ಅವರಿಗೆ ಸರಿಯಾದ ಪಾವತಿ ಸಿಗಲು ನೆರವಾಗುವುದಕ್ಕಾಗಿ ಮಾತ್ರ. {privacy} · ಪ್ರಶ್ನೆಗಳು ಅಥವಾ ಅಳಿಸುವ ವಿನಂತಿಗಳು: {email}"),
    "privacy": ("Privacy notice", "गोपनीयता सूचना", "ಗೌಪ್ಯತಾ ಸೂಚನೆ"),
    "n_promise": ("Thank you. We have noted the date you gave and will follow up only on that date.", "धन्यवाद। हमने आपकी दी हुई तारीख दर्ज कर ली है और केवल उसी तारीख को संपर्क करेंगे।", "ಧನ್ಯವಾದಗಳು. ನೀವು ನೀಡಿದ ದಿನಾಂಕವನ್ನು ದಾಖಲಿಸಿದ್ದೇವೆ; ಆ ದಿನಾಂಕದಂದು ಮಾತ್ರ ನಿಮ್ಮನ್ನು ಸಂಪರ್ಕಿಸುತ್ತೇವೆ."),
    "n_dispute": ("Your dispute has been recorded. The supplier will contact you.", "आपका विवाद दर्ज कर लिया गया है। आपूर्तिकर्ता आपसे संपर्क करेगा।", "ನಿಮ್ಮ ವಿವಾದ ದಾಖಲಾಗಿದೆ. ಪೂರೈಕೆದಾರರು ನಿಮ್ಮನ್ನು ಸಂಪರ್ಕಿಸುತ್ತಾರೆ."),
    "back_inv": ("Back to the invoice", "इनवॉइस पर वापस जाएँ", "ಇನ್‌ವಾಯ್ಸ್‌ಗೆ ಹಿಂತಿರುಗಿ"),
    "bad_date_t": ("That date is not valid", "यह तारीख मान्य नहीं है", "ಈ ದಿನಾಂಕ ಮಾನ್ಯವಲ್ಲ"),
    "bad_date_1": ("Please go back and choose a date.", "कृपया वापस जाकर तारीख चुनें।", "ದಯವಿಟ್ಟು ಹಿಂದೆ ಹೋಗಿ ದಿನಾಂಕ ಆಯ್ಕೆಮಾಡಿ."),
    "bad_date_2": ("Please choose a date within the next {n} days.", "कृपया अगले {n} दिनों के भीतर की कोई तारीख चुनें।", "ದಯವಿಟ್ಟು ಮುಂದಿನ {n} ದಿನಗಳೊಳಗಿನ ದಿನಾಂಕ ಆಯ್ಕೆಮಾಡಿ."),
    "bad_link_t": ("This link is not valid", "यह लिंक मान्य नहीं है", "ಈ ಲಿಂಕ್ ಮಾನ್ಯವಲ್ಲ"),
    "bad_link_b": ("It may have expired or been replaced. Please ask the supplier for a new link.", "यह समाप्त हो गया या बदल दिया गया हो सकता है। कृपया आपूर्तिकर्ता से नया लिंक माँगें।", "ಇದರ ಅವಧಿ ಮುಗಿದಿರಬಹುದು ಅಥವಾ ಬದಲಾಯಿಸಲ್ಪಟ್ಟಿರಬಹುದು. ದಯವಿಟ್ಟು ಪೂರೈಕೆದಾರರಿಂದ ಹೊಸ ಲಿಂಕ್ ಕೇಳಿ."),
    "many_t": ("Too many attempts", "बहुत अधिक प्रयास", "ತುಂಬಾ ಪ್ರಯತ್ನಗಳು"),
    "many_b": ("Please try again later.", "कृपया बाद में पुनः प्रयास करें।", "ದಯವಿಟ್ಟು ನಂತರ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ."),
    "reason_t": ("Please choose a reason", "कृपया कारण चुनें", "ದಯವಿಟ್ಟು ಕಾರಣ ಆಯ್ಕೆಮಾಡಿ"),
    "reason_b": ("Go back and pick what the problem is.", "वापस जाकर चुनें कि समस्या क्या है।", "ಹಿಂದೆ ಹೋಗಿ ಸಮಸ್ಯೆ ಏನೆಂದು ಆಯ್ಕೆಮಾಡಿ."),
}
_REASONS = {
    "Goods not received": ("Goods not received", "माल प्राप्त नहीं हुआ", "ಸರಕು ಬಂದಿಲ್ಲ"),
    "Quality issue": ("Quality issue", "गुणवत्ता की समस्या", "ಗುಣಮಟ್ಟದ ಸಮಸ್ಯೆ"),
    "Wrong amount": ("Wrong amount", "गलत राशि", "ತಪ್ಪು ಮೊತ್ತ"),
    "Already paid": ("Already paid", "पहले ही भुगतान किया जा चुका है", "ಈಗಾಗಲೇ ಪಾವತಿಸಲಾಗಿದೆ"),
    "Other": ("Other", "अन्य", "ಇತರೆ"),
}


def norm_lang(lang: str | None) -> str:
    return lang if lang in LANGS else "en"


def t(lang: str, key: str, **kw) -> str:
    text = _S[key][LANGS.index(norm_lang(lang))]
    return text.format(**kw) if kw else text


def reason_label(lang: str, reason: str) -> str:
    return _REASONS.get(reason, (reason,) * 3)[LANGS.index(norm_lang(lang))]


def month_abbr(lang: str, month: int) -> str:
    return MONTHS[norm_lang(lang)][month - 1]


# WhatsApp template bodies, Meta numbered-variable format: {{1}} buyer, {{2}} seller, {{3}} invoice, {{4}} amount, {{5}} date.
# English matches blueprint/15_WhatsApp_Template_Tracker.xlsx. Hindi and Kannada are unreviewed drafts (see module note).
WA_BODIES: Dict[str, Dict[str, str]] = {
    "S1": {"en": "Hello {{1}}, this is {{2}}. Invoice {{3}} for Rs {{4}} is due on {{5}}. You can view the invoice and pay by UPI using the button below. Thank you.",
           "hi": "नमस्ते {{1}}, यह {{2}} की ओर से है। इनवॉइस {{3}}, Rs {{4}}, की देय तारीख {{5}} है। इनवॉइस देखने और UPI से भुगतान करने के लिए नीचे दिए बटन का उपयोग करें। धन्यवाद।",
           "kn": "ನಮಸ್ಕಾರ {{1}}, ಇದು {{2}} ಅವರಿಂದ. ಇನ್‌ವಾಯ್ಸ್ {{3}}, Rs {{4}}, ಪಾವತಿಯ ಗಡುವು {{5}}. ಇನ್‌ವಾಯ್ಸ್ ನೋಡಲು ಮತ್ತು UPI ಮೂಲಕ ಪಾವತಿಸಲು ಕೆಳಗಿನ ಬಟನ್ ಬಳಸಿ. ಧನ್ಯವಾದಗಳು."},
    "S2": {"en": "Hello {{1}}, a reminder from {{2}}: invoice {{3}} for Rs {{4}} is due today, {{5}}. Please pay using the button below. Thank you.",
           "hi": "नमस्ते {{1}}, {{2}} की ओर से अनुस्मारक: इनवॉइस {{3}}, Rs {{4}}, आज {{5}} को देय है। कृपया नीचे दिए बटन से भुगतान करें। धन्यवाद।",
           "kn": "ನಮಸ್ಕಾರ {{1}}, {{2}} ಅವರಿಂದ ಜ್ಞಾಪನೆ: ಇನ್‌ವಾಯ್ಸ್ {{3}}, Rs {{4}}, ಇಂದು {{5}} ರಂದು ಪಾವತಿಸಬೇಕಿದೆ. ದಯವಿಟ್ಟು ಕೆಳಗಿನ ಬಟನ್ ಮೂಲಕ ಪಾವತಿಸಿ. ಧನ್ಯವಾದಗಳು."},
    "S3": {"en": "Hello {{1}}, invoice {{3}} from {{2}} for Rs {{4}} was due on {{5}} and is now 3 days overdue. Please share the payment date or pay using the button below. Thank you.",
           "hi": "नमस्ते {{1}}, {{2}} का इनवॉइस {{3}}, Rs {{4}}, {{5}} को देय था और अब 3 दिन विलंबित है। कृपया भुगतान की तारीख बताएँ या नीचे दिए बटन से भुगतान करें। धन्यवाद।",
           "kn": "ನಮಸ್ಕಾರ {{1}}, {{2}} ಅವರ ಇನ್‌ವಾಯ್ಸ್ {{3}}, Rs {{4}}, {{5}} ರಂದು ಪಾವತಿಸಬೇಕಿತ್ತು ಮತ್ತು ಈಗ 3 ದಿನ ತಡವಾಗಿದೆ. ದಯವಿಟ್ಟು ಪಾವತಿ ದಿನಾಂಕ ತಿಳಿಸಿ ಅಥವಾ ಕೆಳಗಿನ ಬಟನ್ ಮೂಲಕ ಪಾವತಿಸಿ. ಧನ್ಯವಾದಗಳು."},
    "S4": {"en": "Hello {{1}}, invoice {{3}} from {{2}} for Rs {{4}} is 10 days past its due date of {{5}}. Under the MSMED Act, payment to a micro or small supplier is due within the agreed period, at most 45 days. Please confirm the payment date using the button below. Thank you.",
           "hi": "नमस्ते {{1}}, {{2}} का इनवॉइस {{3}}, Rs {{4}}, अपनी देय तारीख {{5}} से 10 दिन आगे निकल चुका है। MSMED अधिनियम के अंतर्गत सूक्ष्म या लघु आपूर्तिकर्ता को भुगतान सहमत अवधि के भीतर, अधिकतम 45 दिनों में, देय होता है। कृपया नीचे दिए बटन से भुगतान की तारीख की पुष्टि करें। धन्यवाद।",
           "kn": "ನಮಸ್ಕಾರ {{1}}, {{2}} ಅವರ ಇನ್‌ವಾಯ್ಸ್ {{3}}, Rs {{4}}, ಪಾವತಿಯ ಗಡುವು {{5}} ಕಳೆದು 10 ದಿನಗಳಾಗಿವೆ. MSMED ಕಾಯ್ದೆಯ ಪ್ರಕಾರ ಸೂಕ್ಷ್ಮ ಅಥವಾ ಸಣ್ಣ ಪೂರೈಕೆದಾರರಿಗೆ ಪಾವತಿಯು ಒಪ್ಪಿದ ಅವಧಿಯೊಳಗೆ, ಗರಿಷ್ಠ 45 ದಿನಗಳೊಳಗೆ ಆಗಬೇಕು. ದಯವಿಟ್ಟು ಕೆಳಗಿನ ಬಟನ್ ಮೂಲಕ ಪಾವತಿ ದಿನಾಂಕವನ್ನು ದೃಢೀಕರಿಸಿ. ಧನ್ಯವಾದಗಳು."},
    "S5": {"en": "Hello {{1}}, invoice {{3}} from {{2}} for Rs {{4}} is now 30 days overdue. Please pay, or tell us a date you can commit to, using the button below. If there is a dispute, please let us know. Thank you.",
           "hi": "नमस्ते {{1}}, {{2}} का इनवॉइस {{3}}, Rs {{4}}, अब 30 दिन विलंबित है। कृपया नीचे दिए बटन से भुगतान करें या कोई तारीख बताएँ जिस पर आप भुगतान कर सकें। यदि कोई विवाद है तो कृपया हमें बताएँ। धन्यवाद।",
           "kn": "ನಮಸ್ಕಾರ {{1}}, {{2}} ಅವರ ಇನ್‌ವಾಯ್ಸ್ {{3}}, Rs {{4}}, ಈಗ 30 ದಿನ ತಡವಾಗಿದೆ. ದಯವಿಟ್ಟು ಕೆಳಗಿನ ಬಟನ್ ಮೂಲಕ ಪಾವತಿಸಿ, ಅಥವಾ ನೀವು ಪಾವತಿಸಬಹುದಾದ ದಿನಾಂಕ ತಿಳಿಸಿ. ವಿವಾದವಿದ್ದರೆ ದಯವಿಟ್ಟು ತಿಳಿಸಿ. ಧನ್ಯವಾದಗಳು."},
    "P1": {"en": "Hello {{1}}, this is a reminder from {{2}}: you told us invoice {{3}} for Rs {{4}} would be paid on {{5}}. Please pay today using the button below. Thank you.",
           "hi": "नमस्ते {{1}}, {{2}} की ओर से अनुस्मारक: आपने बताया था कि इनवॉइस {{3}}, Rs {{4}}, का भुगतान {{5}} को होगा। कृपया आज नीचे दिए बटन से भुगतान करें। धन्यवाद।",
           "kn": "ನಮಸ್ಕಾರ {{1}}, {{2}} ಅವರಿಂದ ಜ್ಞಾಪನೆ: ಇನ್‌ವಾಯ್ಸ್ {{3}}, Rs {{4}}, {{5}} ರಂದು ಪಾವತಿಯಾಗುತ್ತದೆ ಎಂದು ನೀವು ತಿಳಿಸಿದ್ದಿರಿ. ದಯವಿಟ್ಟು ಇಂದು ಕೆಳಗಿನ ಬಟನ್ ಮೂಲಕ ಪಾವತಿಸಿ. ಧನ್ಯವಾದಗಳು."},
    "S6": {"en": "Hello {{1}}, thank you for confirming. {{2}} has noted that invoice {{3}} for Rs {{4}} will be paid on {{5}}. We will follow up only on that date. Thank you.",
           "hi": "नमस्ते {{1}}, पुष्टि के लिए धन्यवाद। {{2}} ने दर्ज किया है कि इनवॉइस {{3}}, Rs {{4}}, का भुगतान {{5}} को किया जाएगा। हम केवल उसी तारीख को संपर्क करेंगे। धन्यवाद।",
           "kn": "ನಮಸ್ಕಾರ {{1}}, ದೃಢೀಕರಿಸಿದ್ದಕ್ಕೆ ಧನ್ಯವಾದಗಳು. ಇನ್‌ವಾಯ್ಸ್ {{3}}, Rs {{4}}, {{5}} ರಂದು ಪಾವತಿಯಾಗುತ್ತದೆ ಎಂದು {{2}} ದಾಖಲಿಸಿದ್ದಾರೆ. ಆ ದಿನಾಂಕದಂದು ಮಾತ್ರ ನಾವು ಸಂಪರ್ಕಿಸುತ್ತೇವೆ. ಧನ್ಯವಾದಗಳು."},
    "S7": {"en": "Hello {{1}}, we have received your payment for invoice {{3}} of Rs {{4}} to {{2}}. Thank you. No further reminders will be sent for this invoice.",
           "hi": "नमस्ते {{1}}, {{2}} को इनवॉइस {{3}}, Rs {{4}}, का आपका भुगतान प्राप्त हो गया है। धन्यवाद। इस इनवॉइस के लिए अब कोई अनुस्मारक नहीं भेजा जाएगा।",
           "kn": "ನಮಸ್ಕಾರ {{1}}, {{2}} ಅವರಿಗೆ ನೀವು ಮಾಡಿದ ಇನ್‌ವಾಯ್ಸ್ {{3}} (Rs {{4}}) ಪಾವತಿ ಸ್ವೀಕೃತವಾಗಿದೆ. ಧನ್ಯವಾದಗಳು. ಈ ಇನ್‌ವಾಯ್ಸ್‌ಗೆ ಇನ್ನು ಮುಂದೆ ಜ್ಞಾಪನೆ ಕಳುಹಿಸುವುದಿಲ್ಲ."},
}
