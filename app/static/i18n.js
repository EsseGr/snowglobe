// UI translations. To add a language: copy one block, translate the values,
// and it appears automatically in the language selector.
export const LANGS = {
  el: {
    _name: "Ελληνικά",
    title: "Χιονόμπαλα",
    hint: "Ανακίνησε το κινητό ή σύρε με το δάχτυλο/ποντίκι",
    enableMotion: "Ενεργοποίηση ανακίνησης",
    choosePhoto: "Επιλογή φωτογραφίας",
    stepPhoto: "Φωτογραφία και Από",
    stepFigure: "Φιγούρα",
    stepRingBase: "Δαχτυλίδι και Βάση",
    stepSnow: "Χιόνι",
    back: "Πίσω",
    next: "Επόμενο",
    engravingDefault: "Καλά Χριστούγεννα",
    premium: "Premium",
    engraving: "Χάραξη",
    engravingPlaceholder: "π.χ. Καλά Χριστούγεννα 2026",
    shapePlaque: "Πινακίδα",
    shapeSphere: "Σφαίρα",
    shapeCutout: "Φιγούρες",
    segmenting: "Αναζήτηση ατόμων… (την πρώτη φορά κατεβαίνει ένα μοντέλο ~16 MB)",
    noPeople: "Δεν βρέθηκαν άτομα",
    baseWood: "Ξύλο",
    baseGold: "Χρυσό",
    baseIce: "Πάγος",
    snowAmount: "Ποσότητα χιονιού",
    snowSize: "Μέγεθος χιονιού",
    snowColor: "Χρώμα χιονιού",
    share: "Δημιουργία συνδέσμου",
    copy: "Αντιγραφή",
    copied: "Αντιγράφηκε",
    uploading: "Αποστολή…",
    done: "Έτοιμο! Μοιράσου τον σύνδεσμο.",
    errType: "Επιτρέπονται μόνο JPEG, PNG ή WebP.",
    errTooLarge: "Η φωτογραφία είναι πολύ μεγάλη.",
    errRate: "Πάρα πολλές αποστολές, δοκίμασε αργότερα.",
    errGeneric: "Κάτι πήγε στραβά.",
    errNotFound: "Η χιονόμπαλα δεν βρέθηκε.",
    errWebgl: "Το WebGL δεν υποστηρίζεται σε αυτή τη συσκευή.",
    fromLabel: "Από",
    fromPlaceholder: "Το όνομά σου (προαιρετικό)",
    giftFrom: "Δώρο από {name}",
    giftAnon: "Ένα δώρο για σένα",
    wipeHint: "Σκούπισε την παγωνιά",
    saveShelf: "Αποθήκευση στο ράφι",
    savedShelf: "Αποθηκεύτηκε",
    errSave: "Δεν ήταν δυνατή η αποθήκευση σε αυτή τη συσκευή.",
    shelf: "Ράφι",
    shelfEmpty: "Το ράφι είναι άδειο",
    unknownSender: "Άγνωστος αποστολέας",
    newGlobe: "Νέα χιονόμπαλα",
    tabReceived: "Ληφθέντα",
    tabOutbox: "Εξερχόμενα",
    outboxEmpty: "Δεν έχεις στείλει ακόμα χιονόμπαλα από αυτή τη συσκευή",
    copyLink: "Αντιγραφή συνδέσμου",
    shareLink: "Κοινοποίηση",
    makeOwn: "Φτιάξε κι εσύ μία",
  },
  en: {
    _name: "English",
    title: "Snowglobe",
    hint: "Shake your phone, or drag with finger/mouse",
    enableMotion: "Enable shake",
    choosePhoto: "Choose a photo",
    stepPhoto: "Photo and From",
    stepFigure: "Figure",
    stepRingBase: "Ring and Base",
    stepSnow: "Snow",
    back: "Back",
    next: "Next",
    engravingDefault: "Merry Christmas",
    premium: "Premium",
    engraving: "Engraving",
    engravingPlaceholder: "e.g. Merry Christmas 2026",
    shapePlaque: "Sign",
    shapeSphere: "Sphere",
    shapeCutout: "Figures",
    segmenting: "Looking for people… (the first time a ~16 MB model is downloaded)",
    noPeople: "No people found",
    baseWood: "Wood",
    baseGold: "Gold",
    baseIce: "Ice",
    snowAmount: "Snow amount",
    snowSize: "Snow size",
    snowColor: "Snow color",
    share: "Create share link",
    copy: "Copy",
    copied: "Copied",
    uploading: "Uploading…",
    done: "Done! Share the link.",
    errType: "Only JPEG, PNG or WebP are allowed.",
    errTooLarge: "The photo is too large.",
    errRate: "Too many uploads, try again later.",
    errGeneric: "Something went wrong.",
    errNotFound: "Snowglobe not found.",
    errWebgl: "WebGL is not supported on this device.",
    fromLabel: "From",
    fromPlaceholder: "Your name (optional)",
    giftFrom: "A gift from {name}",
    giftAnon: "A gift for you",
    wipeHint: "Wipe off the frost",
    saveShelf: "Save to shelf",
    savedShelf: "Saved",
    errSave: "Could not save on this device.",
    shelf: "Shelf",
    shelfEmpty: "The shelf is empty",
    unknownSender: "Unknown sender",
    newGlobe: "New snowglobe",
    tabReceived: "Received",
    tabOutbox: "Sent",
    outboxEmpty: "You haven't sent any snowglobes from this device yet",
    copyLink: "Copy link",
    shareLink: "Share",
    makeOwn: "Make one too",
  },
};

let current = "en";

export function pickLang(defaultLang) {
  const saved = localStorage.getItem("sg-lang");
  if (saved && LANGS[saved]) return saved;
  return LANGS[defaultLang] ? defaultLang : "en";
}

export function t(key) {
  return (LANGS[current] && LANGS[current][key]) || LANGS.en[key] || key;
}

export function getLang() { return current; }

export function setLang(code) {
  if (!LANGS[code]) code = "en";
  current = code;
  localStorage.setItem("sg-lang", code);
  document.documentElement.lang = code;
  document.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => { el.placeholder = t(el.dataset.i18nPlaceholder); });
  document.title = t("title");
}
