const Anthropic = require('@anthropic-ai/sdk');
const rules = require('./rules.json');
const { findCJProduct } = require('./cj');

const client = new Anthropic({ apiKey: process.env.ANTHROPIC_API_KEY });

function getActiveHolidays() {
  const now = new Date();
  return rules.holidays.filter(h => {
    const holidayDate = new Date(h.date);
    const daysUntil = (holidayDate - now) / (1000 * 60 * 60 * 24);
    return daysUntil > 0 && daysUntil <= h.start_listing_days_before;
  });
}

async function getProductIdeas(holiday, existingTitles = []) {
  const prompt = `You are a dropshipping buyer sourcing holiday products from CJDropshipping.

Find ${rules.products.max_per_run} products to list for ${holiday.name} (${holiday.date}).

CJDropshipping catalog reality — they stock these types of ${holiday.name} items well:
- Small decorations: pumpkin lights, skull ornaments, ghost figurines, spider web sets
- Party accessories: themed earrings, bracelets, rings, hair clips
- Table decor: themed candle holders, plates, cups, banners
- LED lights: skull string lights, pumpkin lanterns, ghost projectors
- Novelty props: skull cutlery, cauldron bowls, witch hats, fake cobwebs

Price reality on CJ: most items cost $1–$12 from supplier. Price retail at $9.99–$29.99.

Rules:
- Keep retail_price between $9.99 and $29.99 — CJ items are small/affordable
- Margin minimum: ${rules.margins.minimum_pct}%
- Skip anything similar to: ${existingTitles.slice(0,10).join(', ') || 'none'}
- search_keyword must be 2–4 words, starting with "halloween" or the holiday name
- Use simple broad terms CJ actually has in stock

Return ONLY a JSON array:
[
  {
    "search_keyword": "halloween skull light",
    "category": "decor|prop|light|candy|costume|fx",
    "retail_price": 14.99,
    "was_price": 19.99,
    "badge": "Best Seller|New|Sale|Fan Fav",
    "tags": ["halloween","decor"],
    "is_preorder": false,
    "ai_score": 82
  }
]`;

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

async function researchProducts(holiday, existingTitles = []) {
  const ideas = await getProductIdeas(holiday, existingTitles);
  const results = [];
  const usedPids = new Set();

  for (const idea of ideas) {
    try {
      const match = await findCJProduct(idea.search_keyword, idea.retail_price, rules.margins.minimum_pct);

      if (!match) {
        console.log(`No CJ match for: ${idea.search_keyword}`);
        continue;
      }

      if (usedPids.has(match.cj_pid)) {
        console.log(`Duplicate skipped: ${match.cj_pid}`);
        continue;
      }
      usedPids.add(match.cj_pid);

      const actualMargin = Math.round(((idea.retail_price - match.cost) / idea.retail_price) * 100);
      const title = match.cj_title.length > 80 ? match.cj_title.slice(0, 77) + '...' : match.cj_title;

      results.push({
        title,
        image_url: match.image_url,
        cj_pid: match.cj_pid,
        category: idea.category,
        cost: match.cost,
        price: idea.retail_price,
        was_price: idea.was_price || null,
        margin_pct: actualMargin,
        ship_days: rules.shipping.max_days_standard,
        supplier: 'cjdropshipping',
        carrier: 'YunExpress',
        is_preorder: idea.is_preorder || false,
        badge: idea.badge,
        ai_score: idea.ai_score,
        tags: idea.tags,
        cj_rating: match.cj_rating || null,
        cj_reviews: match.cj_reviews || null,
      });

      await new Promise(r => setTimeout(r, 200));
    } catch (err) {
      console.error(`Lookup failed for "${idea.search_keyword}": ${err.message}`);
    }
  }

  return results;
}

function applyRules(products) {
  return products.filter(p => {
    if (p.margin_pct < rules.margins.minimum_pct) return false;
    if (p.ship_days > rules.shipping.max_days_preorder) return false;
    if (p.ai_score < rules.products.min_ai_score) return false;
    if (!p.image_url) return false;
    return true;
  });
}

module.exports = { getActiveHolidays, researchProducts, applyRules };
