from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton

def get_main_menu_keyboard():
    """Հիմնական մենյուի ստեղնաշար"""
    keyboard = [
        [KeyboardButton("🛍 Ապրանքներ")],
        [KeyboardButton("💰 Հաշվեկշիռ"), KeyboardButton("💎 DASH փոխարժեք")],
        [KeyboardButton("📦 Իմ պատվերները")],
        [KeyboardButton("➕ Համալրել հաշիվը")],
        [KeyboardButton("❓ Օգնություն")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_products_keyboard(products):
    """Ապրանքների ցուցակի ստեղնաշար"""
    keyboard = []
    for product in products:
        keyboard.append([InlineKeyboardButton(
            f"{product.name} - ${product.price_1e:.2f}",
            callback_data=f"product_{product.id}"
        )])
    keyboard.append([InlineKeyboardButton("🔙 Հետ", callback_data="back_to_main")])
    return InlineKeyboardMarkup(keyboard)

def get_product_detail_keyboard(product_id):
    """Ապրանքի մանրամասների ստեղնաշար"""
    keyboard = [
        [
            InlineKeyboardButton("1E", callback_data=f"size_{product_id}_1E"),
            InlineKeyboardButton("2E", callback_data=f"size_{product_id}_2E")
        ],
        [InlineKeyboardButton("🔙 Հետ", callback_data="back_to_products")]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_quantity_keyboard(product_id, size):
    """Քանակի ընտրության ստեղնաշար"""
    keyboard = []
    for qty in range(1, 6):
        keyboard.append([InlineKeyboardButton(
            f"{qty} հատ",
            callback_data=f"qty_{product_id}_{size}_{qty}"
        )])
    keyboard.append([InlineKeyboardButton("🔙 Հետ", callback_data=f"product_{product_id}")])
    return InlineKeyboardMarkup(keyboard)

def get_city_keyboard():
    """Քաղաքի ընտրության ստեղնաշար"""
    keyboard = []
    for city in ARMENIAN_CITIES:
        keyboard.append([InlineKeyboardButton(city, callback_data=f"city_{city}")])
    keyboard.append([InlineKeyboardButton("🔙 Հետ", callback_data="back_to_main")])
    return InlineKeyboardMarkup(keyboard)

def get_confirm_keyboard():
    """Հաստատման ստեղնաշար"""
    keyboard = [
        [
            InlineKeyboardButton("✅ Հաստատել", callback_data="confirm_order"),
            InlineKeyboardButton("❌ Չեղարկել", callback_data="cancel_order")
        ]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_admin_keyboard():
    """Ադմինի ստեղնաշար"""
    keyboard = [
        [InlineKeyboardButton("📊 Վիճակագրություն", callback_data="admin_stats")],
        [InlineKeyboardButton("📦 Պատվերներ", callback_data="admin_orders")],
        [InlineKeyboardButton("💰 Համալրումներ", callback_data="admin_topups")],
        [InlineKeyboardButton("🛍 Ապրանքներ", callback_data="admin_products")],
        [InlineKeyboardButton("👥 Օգտատերեր", callback_data="admin_users")],
        [InlineKeyboardButton("🔙 Հետ", callback_data="back_to_main")]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_admin_orders_keyboard(orders):
    """Ադմինի պատվերների ստեղնաշար"""
    keyboard = []
    for order in orders[:10]:  # Վերջին 10 պատվերները
        status_emoji = {
            'pending': '⏳',
            'processing': '🔄',
            'shipped': '📦',
            'del
