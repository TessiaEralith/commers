"""Creates realistic, mutually linked customers, sessions and orders."""

from __future__ import annotations

import math
import random
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from .dynamics import sample_time_in_day, sample_time_until

CUSTOMER_COLUMNS = (
    "user_id", "registered_at", "age", "gender", "city_tier",
    "loyalty_level", "tenure_days", "is_active",
)
SESSION_COLUMNS = (
    "session_id", "user_id", "session_timestamp", "traffic_source", "device_type",
    "session_duration_sec", "pages_viewed", "ab_test_group", "promo_used", "is_anomaly",
)
ORDER_COLUMNS = (
    "order_id", "session_id", "user_id", "order_timestamp", "main_category",
    "items_count", "discount_pct", "order_amount_rub", "payment_method",
    "delivery_type", "delivery_days", "csat_score", "is_returned", "churn_90d", "is_anomaly",
)

CATEGORIES = ("Electronics", "Apparel", "Home", "Beauty", "FMCG")
CATEGORY_WEIGHTS = (0.18, 0.27, 0.17, 0.16, 0.22)
CATEGORY_BASE_AMOUNTS = {
    "Electronics": 18000.0,
    "Apparel": 4200.0,
    "Home": 7200.0,
    "Beauty": 2600.0,
    "FMCG": 1350.0,
}
TRAFFIC_SOURCES = ("Organic", "Paid_Search", "Social", "Direct", "Email")
DEVICES = ("Mobile_App", "Mobile_Web", "Desktop")
PAYMENTS = ("SBP", "Card_Online", "BNPL_Split", "Cash_on_Delivery")
DELIVERY_TYPES = ("Pickup_Point", "Courier", "Express", "Post")


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class DataFactory:
    """Generate deterministic attributes and collision-resistant session IDs.

    Persisted ID counters are supplied by the writer. Random business attributes
    remain seedable for reproducible tests, while session identifiers deliberately
    use uuid4 so a process restart can never replay an old session key.
    """

    def __init__(
        self,
        rng: random.Random,
        customers: list[dict[str, Any]],
        next_user_number: int,
        next_order_number: int,
        anomaly_probability: float,
    ) -> None:
        self.rng = rng
        # ReplacingMergeTree FINAL does not promise a row order. Stable ordering
        # keeps seeded customer selection deterministic across process restarts.
        self.customers = sorted(customers, key=lambda customer: customer["user_id"])
        self.next_user_number = next_user_number
        self.next_order_number = next_order_number
        self.anomaly_probability = anomaly_probability

    def create_customer(self, now: datetime) -> dict[str, Any]:
        age = int(_clamp(round(self.rng.gauss(36, 12)), 18, 75))
        gender = self.rng.choices(("M", "F", "Unknown"), (0.485, 0.495, 0.02), k=1)[0]
        city_tier = self.rng.choices(("Tier-1", "Tier-2", "Tier-3"), (0.43, 0.34, 0.23), k=1)[0]
        tenure = self.rng.randint(0, 1500)
        registered_at = now - timedelta(days=tenure, seconds=self.rng.randrange(86400))

        # More established users are more likely to have a higher loyalty level.
        if tenure > 1100:
            loyalty = self.rng.choices((0, 1, 2, 3), (0.08, 0.20, 0.42, 0.30), k=1)[0]
        elif tenure > 500:
            loyalty = self.rng.choices((0, 1, 2, 3), (0.18, 0.38, 0.32, 0.12), k=1)[0]
        elif tenure > 120:
            loyalty = self.rng.choices((0, 1, 2, 3), (0.48, 0.34, 0.15, 0.03), k=1)[0]
        else:
            loyalty = self.rng.choices((0, 1, 2, 3), (0.78, 0.18, 0.04, 0.0), k=1)[0]

        customer = {
            "user_id": f"USR_{self.next_user_number:05d}",
            "registered_at": registered_at,
            "age": age,
            "gender": gender,
            "city_tier": city_tier,
            "loyalty_level": loyalty,
            "tenure_days": tenure,
            "is_active": 1,
        }
        self.next_user_number += 1
        self.customers.append(customer)
        return customer

    def customer_rows(self, count: int, now: datetime) -> list[list[Any]]:
        return [self._as_row(self.create_customer(now), CUSTOMER_COLUMNS) for _ in range(count)]

    def maybe_create_customers(self, now: datetime, probability: float) -> list[dict[str, Any]]:
        if self.rng.random() >= probability:
            return []
        # Insert a small group together so the dimension is also written in batches.
        return [self.create_customer(now) for _ in range(self.rng.randint(2, 4))]

    def generate_bundle(
        self,
        order_timestamps: list[datetime],
        conversion_rate: float,
        reference_time: datetime,
        non_conversion_day: date | None = None,
        non_conversion_end: datetime | None = None,
    ) -> tuple[list[list[Any]], list[list[Any]]]:
        """Generate extra non-converting sessions plus one converting session per order."""
        orders_count = len(order_timestamps)
        session_count = max(orders_count, math.ceil(orders_count / conversion_rate))
        sessions: list[list[Any]] = []
        orders: list[list[Any]] = []

        # First create converting sessions. Every generated order points to one
        # unique session and the same user_id.
        for order_time in order_timestamps:
            customer = self._choose_customer()
            anomaly = self.rng.random() < self.anomaly_probability
            session, order = self._converting_pair(customer, order_time, anomaly)
            sessions.append(self._as_row(session, SESSION_COLUMNS))
            orders.append(self._as_row(order, ORDER_COLUMNS))

        # Remaining sessions model visits that did not end in a purchase.
        for _ in range(session_count - orders_count):
            customer = self._choose_customer()
            if non_conversion_day is not None:
                if non_conversion_end is None:
                    moment = sample_time_in_day(self.rng, non_conversion_day)
                else:
                    moment = sample_time_until(
                        self.rng, non_conversion_day, non_conversion_end
                    )
            else:
                moment = reference_time - timedelta(seconds=self.rng.randrange(0, 3600))
            session = self._session(customer, moment, is_anomaly=False)
            sessions.append(self._as_row(session, SESSION_COLUMNS))

        return sessions, orders

    def generate_backfill_day(
        self,
        day: date,
        order_count: int,
        conversion_rate: float,
        now: datetime,
        end_time: datetime | None = None,
    ) -> tuple[list[list[Any]], list[list[Any]]]:
        if order_count <= 0:
            return [], []
        if end_time is None:
            timestamps = sorted(sample_time_in_day(self.rng, day) for _ in range(order_count))
        else:
            timestamps = sorted(
                sample_time_until(self.rng, day, end_time)
                for _ in range(order_count)
            )
        return self.generate_bundle(
            timestamps, conversion_rate, now, non_conversion_day=day,
            non_conversion_end=end_time,
        )

    def _choose_customer(self) -> dict[str, Any]:
        weights = [1.0 + 0.30 * int(customer["loyalty_level"]) for customer in self.customers]
        return self.rng.choices(self.customers, weights=weights, k=1)[0]

    def _converting_pair(
        self, customer: dict[str, Any], order_time: datetime, anomaly: bool
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        duration = self._duration(anomaly)
        session_time = order_time - timedelta(seconds=duration)
        session = self._session(customer, session_time, is_anomaly=anomaly, duration=duration)
        order = self._order(customer, session, order_time, anomaly)
        return session, order

    def _duration(self, anomaly: bool) -> float:
        if anomaly and self.rng.random() < 0.65:
            return float(self.rng.randint(2400, 3600))
        return _clamp(self.rng.lognormvariate(math.log(330), 0.78), 30.0, 3600.0)

    def _session(
        self,
        customer: dict[str, Any],
        moment: datetime,
        *,
        is_anomaly: bool,
        duration: float | None = None,
    ) -> dict[str, Any]:
        traffic_source = self.rng.choices(
            TRAFFIC_SOURCES,
            (0.34, 0.20, 0.17, 0.19, 0.10),
            k=1,
        )[0]
        device_type = self.rng.choices(DEVICES, (0.48, 0.31, 0.21), k=1)[0]
        duration = duration if duration is not None else self._duration(is_anomaly)
        pages = int(_clamp(round(1 + math.log1p(duration / 45) * 2.7 + self.rng.gauss(0, 2.0)), 1, 50))
        if is_anomaly and self.rng.random() < 0.5:
            pages = self.rng.randint(35, 50)
        promo_probability = 0.18 + (0.12 if traffic_source in ("Paid_Search", "Email") else 0.0)
        promo_probability += 0.04 * int(customer["loyalty_level"] >= 2)
        promo_used = int(self.rng.random() < min(promo_probability, 0.8))
        return {
            # Do not derive identifiers from the seeded RNG: the RNG is recreated
            # after restart and would replay session IDs for different users.
            "session_id": uuid.uuid4(),
            "user_id": customer["user_id"],
            "session_timestamp": moment,
            "traffic_source": traffic_source,
            "device_type": device_type,
            "session_duration_sec": round(float(duration), 2),
            "pages_viewed": pages,
            "ab_test_group": self.rng.choice(("Control", "Treatment")),
            "promo_used": promo_used,
            "is_anomaly": int(is_anomaly),
        }

    def _order(
        self,
        customer: dict[str, Any],
        session: dict[str, Any],
        moment: datetime,
        anomaly: bool,
    ) -> dict[str, Any]:
        category = self.rng.choices(CATEGORIES, CATEGORY_WEIGHTS, k=1)[0]
        items = int(_clamp(self.rng.randint(1, 5) + self.rng.randint(0, 3), 1, 25))
        promo = int(session["promo_used"])
        discount = self.rng.uniform(3.0, 24.0) if promo else self.rng.uniform(0.0, 8.0)
        discount += int(customer["loyalty_level"]) * self.rng.uniform(0.0, 2.2)
        discount = round(_clamp(discount, 0.0, 50.0), 2)

        basket = self.rng.lognormvariate(math.log(CATEGORY_BASE_AMOUNTS[category]), 0.62)
        basket *= math.sqrt(max(items, 1) / 2.5)
        if anomaly:
            basket *= self.rng.uniform(4.0, 8.0)
        amount = _clamp(basket * (1.0 - discount / 100.0), 150.0, 150000.0)
        amount_decimal = Decimal(f"{amount:.2f}")

        if amount > 30000:
            payment = self.rng.choices(PAYMENTS, (0.20, 0.36, 0.38, 0.06), k=1)[0]
        else:
            payment = self.rng.choices(PAYMENTS, (0.30, 0.47, 0.12, 0.11), k=1)[0]

        delivery_type = self.rng.choices(DELIVERY_TYPES, (0.42, 0.36, 0.12, 0.10), k=1)[0]
        delivery_ranges = {
            "Pickup_Point": (2, 7),
            "Courier": (1, 5),
            "Express": (0, 2),
            "Post": (4, 14),
        }
        low, high = delivery_ranges[delivery_type]
        delivery_days = self.rng.randint(low, high)
        if anomaly and self.rng.random() < 0.75:
            delivery_days = self.rng.randint(15, 21)

        return_probability = 0.035
        return_probability += 0.075 if category == "Apparel" else 0.0
        return_probability += 0.045 if category == "Electronics" else 0.0
        return_probability += 0.09 if delivery_days > 10 else 0.0
        return_probability += 0.035 if anomaly else 0.0
        is_returned = int(self.rng.random() < min(return_probability, 0.65))

        csat: int | None
        if self.rng.random() < 0.24:
            csat = None
        elif is_returned or delivery_days > 10:
            csat = self.rng.choices((1, 2, 3, 4, 5), (0.22, 0.30, 0.30, 0.14, 0.04), k=1)[0]
        else:
            csat = self.rng.choices((1, 2, 3, 4, 5), (0.02, 0.04, 0.12, 0.34, 0.48), k=1)[0]

        churn_probability = 0.035 + (0.10 if customer["loyalty_level"] == 0 else 0.0)
        churn_probability += 0.13 if is_returned else 0.0
        churn_probability += 0.16 if csat is not None and csat <= 2 else 0.0
        churn_probability += 0.06 if customer["tenure_days"] < 60 else 0.0
        churn_90d = int(self.rng.random() < min(churn_probability, 0.75))

        order_id = f"ORD_{self.next_order_number:09d}"
        self.next_order_number += 1
        return {
            "order_id": order_id,
            "session_id": session["session_id"],
            "user_id": customer["user_id"],
            "order_timestamp": moment,
            "main_category": category,
            "items_count": items,
            "discount_pct": discount,
            "order_amount_rub": amount_decimal,
            "payment_method": payment,
            "delivery_type": delivery_type,
            "delivery_days": delivery_days,
            "csat_score": csat,
            "is_returned": is_returned,
            "churn_90d": churn_90d,
            "is_anomaly": int(anomaly),
        }

    @staticmethod
    def _as_row(record: dict[str, Any], columns: tuple[str, ...]) -> list[Any]:
        return [record[column] for column in columns]
