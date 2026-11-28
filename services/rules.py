"""Do'konning bot bajaradigan biznes qoidalari bir joyda. Pul butun so'mda.

Cashback qo'shish (3%) va kassada ishlatish Billz'da bo'ladi. Bu yerdagi `cashback_percent`
faqat mijozga ko'rsatiladigan matnlar uchun.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class BusinessRules:
    cashback_percent: int = 3  # Billz sozlamasi bilan bir xil bo'lishi kerak (faqat matnda)
    cashback_lifetime_days: int = 90  # cashback necha kun amal qiladi (kuydirishni bot bajaradi)
    birthday_discount_percent: int = 10
    birthday_extra_days: int = 3  # tug'ilgan kundan keyin yana necha kun amal qiladi
    referral_bonus: int = 30_000
    referral_min_purchase: int = 300_000  # do'stning birinchi xaridi kamida shuncha bo'lsa
    reengagement_stages: tuple[int, ...] = (60, 90, 120)
