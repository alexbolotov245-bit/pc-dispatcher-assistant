from services.dialogue import canonical_confirmation, classify_for_worker


def test_corrects_close_surname_only_with_explicit_agreement():
    assert classify_for_worker("Болотов, да, я буду.", "Болотов", "Да, я буду") == "yes"
    assert canonical_confirmation("Болоков дай я буду.", "Болотов", "Да, я буду") == "Болотов, да, я буду."
    assert classify_for_worker("Болока дай я буду.", "Болотов", "Да, я буду") == "unclear"
    assert classify_for_worker("Болотов, я не буду.", "Болотов", "Да, я буду") == "no"
    assert classify_for_worker("Нет, меня не будет.", "Болотов", "Да, я буду") == "no"
    assert classify_for_worker("Иванов, да, я буду.", "Болотов", "Да, я буду") == "unclear"
    assert classify_for_worker("Болотов, если смогу, да, я буду.", "Болотов", "Да, я буду") == "unclear"


def test_threshold_is_seventy_percent():
    assert classify_for_worker("Соколов, да, я буду", "Соколин", "Да, я буду") == "yes"
    assert classify_for_worker("Котов, да, я буду", "Соколов", "Да, я буду") == "unclear"
