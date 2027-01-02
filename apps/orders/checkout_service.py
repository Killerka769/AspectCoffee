import logging
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.conf import settings
from apps.users.models import User, BonusTransaction, Address
from apps.orders.models import Order, OrderItem, Cart
from apps.partners.services import buyer_discount_amount, get_effective_buyer_discount

class CheckoutService:
    def __init__(self, request):
        self.request = request
        self.user = request.user
        self.session_key = request.session.session_key

    def get_checkout_data(self):
        if self.user.is_authenticated:
            cart = Cart.objects.filter(user=self.user).first()
        else:
            cart = Cart.objects.filter(session_key=self.session_key).first()

        if not cart or cart.items.count() == 0:
            return None

        addresses = []
        if self.user.is_authenticated:
            addresses = self.user.addresses.all()

        return {
            'cart': cart,
            'addresses': addresses,
            'user': self.user
        }

    @transaction.atomic
    def place_order(self, data, order_user=None):
        if data.get("payment_method") == Order.PAYMENT_COD and not settings.PAYMENT_COD_ENABLED:
            raise ValueError("Оплата при получении недоступна")
        if self.user.is_authenticated:
            cart = Cart.objects.get(user=self.user)
        else:
            cart = Cart.objects.get(session_key=self.session_key)

        if cart.items.count() == 0:
            raise ValueError("Корзина пуста")

        resolved_order_user = order_user
        if resolved_order_user is None and self.user.is_authenticated:
            resolved_order_user = self.user

        # Update user profile if authenticated
        if resolved_order_user is not None:
            resolved_order_user.first_name = data.get("first_name", "")
            resolved_order_user.last_name = data.get("last_name", "")
            resolved_order_user.phone = data.get("phone", "")
            resolved_order_user.email = data.get("email", "")
            if data.get("city"):
                resolved_order_user.city = data.get("city")
            resolved_order_user.save()

        # Стоимость доставки определяется только на сервере и не берётся из POST.
        # Самовывоз и собственный курьер — бесплатны (фиксированно); для СДЭК
        # стоимость уже пересчитана в views.py через CDEK API, здесь она лишь
        # валидируется как неотрицательное число.
        delivery_type = data.get("delivery_type")
        if delivery_type == Order.DELIVERY_PICKUP:
            delivery_cost = Decimal("0")
        elif delivery_type == Order.DELIVERY_COURIER:
            delivery_cost = Decimal("0")
        elif delivery_type in (Order.DELIVERY_CDEK_PVZ, Order.DELIVERY_CDEK_DOOR):
            try:
                delivery_cost = Decimal(str(data.get("cdek_delivery_cost") or "0"))
            except (InvalidOperation, TypeError, ValueError):
                raise ValueError("Не удалось определить стоимость доставки")
            if delivery_cost < 0:
                raise ValueError("Некорректная стоимость доставки")
        else:
            raise ValueError("Неизвестный способ доставки")

        # Реферальная скидка покупателя. Контакты подставляем для анти-фарм
        # проверки (совпадение email/телефона с данными партнёра).
        cart._buyer_phone = data.get("phone", "")
        cart._buyer_email = data.get("email", "")
        referral_percent = get_effective_buyer_discount(self.request, resolved_order_user, cart)
        referral_amount = buyer_discount_amount(cart.subtotal, referral_percent)
        cart.set_referral_discount(referral_amount, referral_percent)

        order_total = cart.total + delivery_cost

        # Списание с баланса: полная оплата («internal») или частичная при онлайн-оплате.
        balance_to_use = Decimal("0")
        payment_method = data.get("payment_method")
        if payment_method == Order.PAYMENT_INTERNAL:
            balance_to_use = order_total
        elif data.get("use_balance") and payment_method in (Order.PAYMENT_CARD, Order.PAYMENT_SBP):
            balance_to_use = order_total  # фактически спишем доступный остаток (ограничивается ниже)

        if balance_to_use > 0:
            if not self.user.is_authenticated:
                raise ValueError("Оплата внутренним счетом доступна только для авторизованных пользователей")
            payment_user = User.objects.select_for_update().get(pk=self.user.pk)
            if payment_method == Order.PAYMENT_INTERNAL and payment_user.balance < order_total:
                raise ValueError(f"Недостаточно средств на балансе. Ваш баланс: {payment_user.balance} ₽")
            if payment_method != Order.PAYMENT_INTERNAL:
                balance_to_use = min(balance_to_use, payment_user.balance)
            if balance_to_use > 0:
                payment_user.balance -= balance_to_use
                payment_user.save(update_fields=["balance"])
                self.user.balance = payment_user.balance
                BonusTransaction.objects.create(
                    user=payment_user,
                    amount=-balance_to_use,
                    type=BonusTransaction.TYPE_SPEND,
                    description="Оплата заказа",
                )

        if data["delivery_type"] == "cdek_pvz" and not data.get("cdek_pvz_code"):
             raise ValueError("Пожалуйста, выберите пункт выдачи СДЭК на карте")

        order = Order(
            user=resolved_order_user,
            delivery_type=data["delivery_type"],
            payment_method=data["payment_method"],
            promo_code=cart.promo_code,
            discount_amount=cart.discount_amount,
            referral_discount_percent=(
                referral_percent
                if referral_amount > cart.promo_discount_amount
                else 0
            ),
            referral_discount_amount=(
                referral_amount
                if referral_amount > cart.promo_discount_amount
                else Decimal("0")
            ),
            total_amount=order_total,
            balance_paid=balance_to_use,
            contact_name=f"{data.get('first_name', '')} {data.get('last_name', '')}",
            contact_phone=data.get('phone', ''),
            contact_email=data.get('email', ''),
            comment=data.get('comment', ''),
            phone_code=data.get('phone_code', '+7'),
            is_organization=data.get('is_organization') == 'on' or data.get('is_organization') is True,
            org_name=data.get('org_name', ''),
            org_inn=data.get('org_inn', ''),
            recipient_name=data.get('recipient_name', ''),
            recipient_phone=data.get('recipient_phone', ''),
            delivery_address={
                'city': data.get('city', ''),
                'street': data.get('street', ''),
                'house': data.get('house', ''),
                'apartment': data.get('apartment', ''),
                'postal_code': data.get('postal_code', '')
            },
            cdek_pvz_code=data.get('cdek_pvz_code', ''),
            cdek_pvz_address=data.get('cdek_pvz_address', ''),
            delivery_cost=delivery_cost
        )

        # If paid internally (full balance), mark order as paid
        if payment_method == Order.PAYMENT_INTERNAL:
            order.payment_status = "paid"
            order.status = "paid"

        order.save()

        for item in cart.items.all():
            OrderItem.objects.create(
                order=order,
                variant=item.variant,
                product_name=item.variant.product.name,
                variant_description=", ".join(
                    p for p in [
                        f"{item.variant.weight}г",
                        item.variant.get_grind_display(),
                        item.variant.roast_display,
                    ] if p
                ),
                qty=item.qty,
                price_at_order=item.variant.effective_price or item.variant.price
            )

        if cart.promo_code:
            cart.promo_code.used_count += 1
            cart.promo_code.save()

        cart.items.all().delete()
        cart.promo_code = None
        cart.save()

        return order
