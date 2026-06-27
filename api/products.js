const { Redis } = require('@upstash/redis');
const kv = new Redis({ url: process.env.UPSTASH_REDIS_REST_URL, token: process.env.UPSTASH_REDIS_REST_TOKEN });

const PRODUCTS_KEY = 'hs:products';

// Fallback seed products shown before the agent runs for the first time
const SEED_PRODUCTS = [
  { id:'seed-1', title:'Giant Animatronic Spider 4ft', emoji:'🕷', category:'decor',    price:74.99, was_price:119.99, badge:'Best Seller', ship_days:5, carrier:'USPS', is_preorder:false, holiday:'Halloween', holiday_emoji:'🎃', holiday_collection:'halloween', stripe_payment_link:'https://buy.stripe.com/REPLACE_ME', created_at: new Date().toISOString() },
  { id:'seed-2', title:'Witch Costume Set — Adult',    emoji:'🧙', category:'costume',  price:34.99, was_price:49.99,  badge:'Best Seller', ship_days:5, carrier:'USPS', is_preorder:false, holiday:'Halloween', holiday_emoji:'🎃', holiday_collection:'halloween', stripe_payment_link:'https://buy.stripe.com/REPLACE_ME', created_at: new Date().toISOString() },
  { id:'seed-3', title:'LED Skull Lanterns 3-Pack',    emoji:'💀', category:'decor',    price:24.99, was_price:39.99,  badge:'Sale',        ship_days:5, carrier:'USPS', is_preorder:false, holiday:'Halloween', holiday_emoji:'🎃', holiday_collection:'halloween', stripe_payment_link:'https://buy.stripe.com/REPLACE_ME', created_at: new Date().toISOString() },
  { id:'seed-4', title:'Fog Machine + Color LEDs',     emoji:'🌫', category:'fx',       price:59.99, was_price:null,   badge:'New',         ship_days:5, carrier:'USPS', is_preorder:false, holiday:'Halloween', holiday_emoji:'🎃', holiday_collection:'halloween', stripe_payment_link:'https://buy.stripe.com/REPLACE_ME', created_at: new Date().toISOString() },
  { id:'seed-5', title:'Animated Candy Bowl Hand',     emoji:'🍬', category:'prop',     price:36.99, was_price:null,   badge:'Fan Fav',     ship_days:5, carrier:'USPS', is_preorder:false, holiday:'Halloween', holiday_emoji:'🎃', holiday_collection:'halloween', stripe_payment_link:'https://buy.stripe.com/REPLACE_ME', created_at: new Date().toISOString() },
  { id:'seed-6', title:'Inflatable Black Cat 6ft',     emoji:'🐈', category:'decor',    price:54.99, was_price:79.99,  badge:'Best Seller', ship_days:7, carrier:'FedEx',is_preorder:false, holiday:'Halloween', holiday_emoji:'🎃', holiday_collection:'halloween', stripe_payment_link:'https://buy.stripe.com/REPLACE_ME', created_at: new Date().toISOString() },
];

module.exports = async function handler(req, res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Cache-Control', 's-maxage=300'); // cache 5 min on Vercel edge

  const { holiday, category } = req.query;

  try {
    let products = await kv.get(PRODUCTS_KEY);

    // Fall back to seed products if agent hasn't run yet
    if (!products || products.length === 0) {
      products = SEED_PRODUCTS;
    }

    // Filter by holiday collection if requested
    if (holiday) {
      products = products.filter(p => p.holiday_collection === holiday);
    }

    // Filter by category if requested
    if (category && category !== 'all') {
      products = products.filter(p => p.category === category);
    }

    // Sort: best sellers first, then newest
    products.sort((a, b) => {
      const order = { 'Best Seller': 0, 'Fan Fav': 1, 'Sale': 2, 'New': 3 };
      return (order[a.badge] ?? 4) - (order[b.badge] ?? 4);
    });

    return res.status(200).json({ ok: true, products, count: products.length });
  } catch (err) {
    console.error('Products API error:', err);
    // Always return something — fall back to seeds on error
    return res.status(200).json({ ok: true, products: SEED_PRODUCTS, count: SEED_PRODUCTS.length });
  }
};
