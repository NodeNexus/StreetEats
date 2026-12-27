"""What street food is made of, and where it is sold."""

# name, state and districts as they are written in the market data of data.gov.in, the present name first.
# Chennai's own market is not in there, but the farmers' markets in the south of the city are.
CITIES = [
    ("Ahmedabad", "Gujarat", "Ahmedabad"),
    ("Bengaluru", "Karnataka", "Bengaluru|Bangalore"),
    ("Chennai", "Tamil Nadu", "Chengalpet|Chengalpattu"),
    ("Delhi", "NCT of Delhi", "Delhi"),
    ("Hyderabad", "Telangana", "Hyderabad"),
    ("Indore", "Madhya Pradesh", "Indore"),
    ("Kolkata", "West Bengal", "Kolkata"),
    ("Lucknow", "Uttar Pradesh", "Lucknow"),
    ("Mumbai", "Maharashtra", "Mumbai"),
    ("Pune", "Maharashtra", "Pune"),
]

# name, Hindi name, category, unit, names in the market data (None: it is not traded there, or in another form)
ITEMS = [
    ("Brinjal", "बैंगन", "Vegetables", "kg", "Brinjal"),
    ("Cabbage", "पत्ता गोभी", "Vegetables", "kg", "Cabbage"),
    ("Capsicum", "शिमला मिर्च", "Vegetables", "kg", "Capsicum"),
    ("Carrot", "गाजर", "Vegetables", "kg", "Carrot"),
    ("Cauliflower", "फूल गोभी", "Vegetables", "kg", "Cauliflower"),
    ("Green Chilli", "हरी मिर्च", "Vegetables", "kg", "Green Chilli"),
    ("Green Peas", "मटर", "Vegetables", "kg", "Green Peas"),
    ("Lemon", "नींबू", "Vegetables", "kg", "Lemon|Lime"),
    ("Onion", "प्याज़", "Vegetables", "kg", "Onion"),
    ("Potato", "आलू", "Vegetables", "kg", "Potato"),
    ("Spinach", "पालक", "Vegetables", "bundle", "Spinach"),
    ("Tomato", "टमाटर", "Vegetables", "kg", "Tomato"),

    ("Coriander", "हरा धनिया", "Herbs", "bundle", "Coriander(Leaves)"),
    ("Curry Leaves", "करी पत्ता", "Herbs", "bundle", None),
    ("Mint", "पुदीना", "Herbs", "bundle", "Mint(Pudina)"),

    ("Asafoetida", "हींग", "Spices", "kg", None),
    ("Coriander Powder", "धनिया पाउडर", "Spices", "kg", None),
    ("Cumin Seeds", "जीरा", "Spices", "kg", "Cummin Seed(Jeera)"),
    ("Fenugreek Seeds", "मेथी दाना", "Spices", "kg", "Methi Seeds"),
    ("Garam Masala", "गरम मसाला", "Spices", "kg", None),
    ("Garlic", "लहसुन", "Spices", "kg", "Garlic"),
    ("Ginger", "अदरक", "Spices", "kg", "Ginger(Green)"),
    ("Mustard Seeds", "राई", "Spices", "kg", "Mustard"),
    ("Red Chilli Powder", "लाल मिर्च पाउडर", "Spices", "kg", None),
    ("Turmeric Powder", "हल्दी पाउडर", "Spices", "kg", None),

    ("Arhar Dal", "अरहर दाल", "Staples", "kg", "Arhar Dal(Tur Dal)"),
    ("Besan", "बेसन", "Staples", "kg", None),
    ("Chana Dal", "चना दाल", "Staples", "kg", "Bengal Gram Dal (Chana Dal)"),
    ("Cooking Oil", "तेल", "Staples", "litre", None),
    ("Maida", "मैदा", "Staples", "kg", None),
    ("Moong Dal", "मूंग दाल", "Staples", "kg", "Green Gram Dal (Moong Dal)"),
    ("Poha", "पोहा", "Staples", "kg", None),
    ("Rice", "चावल", "Staples", "kg", "Rice"),
    ("Salt", "नमक", "Staples", "kg", None),
    ("Sugar", "चीनी", "Staples", "kg", "Sugar"),
    ("Suji", "सूजी", "Staples", "kg", None),
    ("Wheat Flour", "आटा", "Staples", "kg", "Wheat Atta"),

    ("Butter", "मक्खन", "Dairy", "kg", None),
    ("Cheese", "चीज़", "Dairy", "kg", None),
    ("Curd", "दही", "Dairy", "kg", None),
    ("Milk", "दूध", "Dairy", "litre", None),
    ("Paneer", "पनीर", "Dairy", "kg", None),

    ("Biscuits", "बिस्कुट", "Bakery", "pack", None),
    ("Bread", "ब्रेड", "Bakery", "pack", None),
    ("Pav", "पाव", "Bakery", "pack", None),

    ("Ketchup", "केचप", "Sauces", "litre", None),
    ("Pickle", "अचार", "Sauces", "kg", None),
    ("Soya Sauce", "सोया सॉस", "Sauces", "litre", None),
    ("Vinegar", "सिरका", "Sauces", "litre", None),

    ("Coffee", "कॉफ़ी", "Drinks and more", "kg", None),
    ("Cornflakes", "कॉर्नफ्लेक्स", "Drinks and more", "pack", None),
    ("Ice", "बर्फ़", "Drinks and more", "kg", None),
    ("Noodles", "नूडल्स", "Drinks and more", "pack", None),
    ("Tea Leaves", "चाय पत्ती", "Drinks and more", "kg", None),
]
CATEGORIES = list(dict.fromkeys(item[2] for item in ITEMS))
