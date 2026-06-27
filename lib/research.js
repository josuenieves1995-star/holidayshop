const Anthropic = require('@anthropic-ai/sdk');
const rules = require('./rules.json');

const client = new Anthropic({ apiKey: process.env.ANTHROPIC_API_KEY });

function getActiveHolidays() {
  const now = new Date();
  return rules.holidays.filter(h => {
    const holidayDate = new Date(h.date);
    const daysUntil = (holidayDate - now) / (1000 * 60 * 60 * 24);
    return daysUntil > 0 && daysUntil <= h.start_listing_days_before;
  });
}

async function researchProducts(holiday, existingTitles = []) {
  const prompt = `You are a dropshipping product researcher for HolidayShop, a holiday-themed storefront.

Research the top-selling products for ${holiday.name} (${holiday.date}).

Rules:
- Supplier cost must allow ${rules.margins.minimum_pct}%+ margin (target ${rules.margins.target_pct}%)
- Price must undercut Spirit Halloween and Amazon by ~${rules.pricing.undercut_by_pct}%
- Round prices to .99
- Only use tracked shipping (USPS, UPS, FedEx, YunExpress, 4PX, DHL) — NO ePacket
- Max shipping: ${rules.shipping.max_days_standard} days standard, ${rules.shipping.max_days_preorder} days pre-order
- Minimum supplier rating: ${rules.suppliers.min_rating} with ${rules.suppliers.min_reviews}+ reviews
- Skip these already-listed products: ${existingTitles.join(', ') || 'none'}

Return ONLY a JSON array of ${rules.products.max_per_run} products. Each product:
{
  "title": "Product name",
  "emoji": "single relevant emoji",
  "category": "costume|decor|fx|candy|prop|light",
  "cost": 12.50,
  "price": 34.99,
  "was_price": 49.99,
  "margin_pct": 64,
  "ship_days": 5,
  "supplier": "zendrop|cjdropshipping|aliexpress",
  "carrier": "USPS|YunExpress|etc",
  "is_preorder": false,
  "badge": "Best Seller|New|Sale|Fan Fav",
  "ai_score": 85,
  "tags": ["halloween","costume","kids"]
}`;

  const message = await client.messages.create({
    model: 'claude-sonnet-4-6',
    max_tokens: 2048,
    messages: [{ role: 'user', content: prompt }]
  });

  const text = message.content[0].text;
  const match = text.match(/\[[\s\S]*\]/);
  if (!match) throw new Error('No JSON array in AI response');
  return JSON.parse(match[0]);
}

function applyRules(products) {
  return products.filter(p => {
    if (p.margin_pct < rules.margins.minimum_pct) return false;
    if (p.ship_days > rules.shipping.max_days_preorder) return false;
    if (!p.carrier || rules.shipping.blocked_methods.some(b => p.carrier.toLowerCase().includes(b.toLowerCase()))) return false;
    if (p.ai_score < rules.products.min_ai_score) return false;
    return true;
  });
}

module.exports = { getActiveHolidays, researchProducts, applyRules };
