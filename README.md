# StreetEats

Stock, wholesale prices and orders for street food stalls and their suppliers. A small web app that is made for phones.

**[Look around in a made-up market](https://nodenexus.github.io/StreetEats/)**. The whole program runs in your browser there, nothing to install.

![The price of onions in Mumbai over 30 days, with what the stall paid, who sells them and what they cost in other cities](docs/price.png)

## What it does

**For a stall**

- **Stock.** What is there, how many days it lasts, and what was thrown away in two weeks and what that cost. In the evening you type what is left, and the rest counts as used.
- **Shopping list.** Everything that runs low, filled up again, with the cheapest way to buy it. Delivery fees and smallest orders are included.
- **Orders.** Sent, confirmed, arrived, paid. When goods arrive, they are in the stock with one tap.
- **Prices.** What the goods cost at the wholesale market, how that changed, and what you paid yourself.

**For a supplier**

- **Offers.** Your price list, next to the wholesale price in your city.
- **Orders.** What is new, what has to be delivered and what is not paid yet. Before you confirm, you see how fast this stall has paid so far.

Both can rate each other, once for each delivered order. Goods have English and Hindi names.

![Start page, stock and a price on a phone](docs/phone.png)

## Try it

You need Python 3.10 or newer.

```bash
git clone https://github.com/NodeNexus/StreetEats.git
cd StreetEats
pip install -r requirements.txt
python app.py --sample
```

Open http://localhost:8000 and look around as a stall or as a supplier. The made-up market is new at every start.

## Use it

```bash
python app.py
```

Now the market is empty, and people join with their phone number and a password. Everything is in one file, `data/streeteats.db`. Copy it for a backup.

`python app.py --host 0.0.0.0` lets phones in the same network use it. On the internet it needs HTTPS in front of it, for example a Cloudflare tunnel or nginx.

| Setting (environment variable) | What for |
| --- | --- |
| `DATA_GOV_IN_KEY` | Official prices, see below |
| `STREETEATS_DATA` | Another folder for the database |
| `STREETEATS_HTTPS=1` | Logins only travel over HTTPS |

## Official prices

The Ministry of Agriculture publishes the prices of most wholesale markets in India on [data.gov.in](https://www.data.gov.in/resource/variety-wise-daily-market-prices-data-commodity). A key is free after signing up there. With `DATA_GOV_IN_KEY` set, the page "Prices" gets a button for your city. For all cities where somebody has an account:

```bash
flask --app streeteats prices --days 90   # the first time
flask --app streeteats prices             # every day after that, for example with cron
```

On days without official prices, people can tell each other what they paid at the market. The price in the middle counts, so a single wrong one changes nothing, and official prices always win.

## How the cheapest way is found

Ordering each item where it is cheapest can cost more in the end, because every supplier takes a delivery fee and has a smallest order. So all combinations of suppliers in the city are tried (up to 12 of them). If one does not reach the smallest order, goods are moved there from others that can do without them, in the order of the lowest extra cost.

This is not always perfect. In 3,000 small random markets where every possible plan could be compared, it found the cheapest one in 98 %.

## Safety

- Passwords are stored with scrypt. After five wrong ones, a number is closed for ten minutes.
- A new password logs out all other devices.
- Forms from other websites are refused, and pages load nothing from other servers.
- Phone numbers are only shown to the two sides of an order.
- If a price changes while somebody is choosing, nothing is ordered until they have seen the new one.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -n auto
```

188 tests. Many of them use the pages like a person: they read them, fill in the forms and press the buttons, from joining to the last review. The prices are tested with real rows from Pune.

## What it does not do

- It moves no money. Suppliers only note that an order is paid.
- It sends no messages. A supplier has to look at the page to see new orders.
- It does not check whether a phone number belongs to the person who joins with it.
- It knows 10 cities and 54 goods. More of them are one line each in [catalogue.py](streeteats/catalogue.py).
