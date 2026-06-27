const Anthropic = require('@anthropic-ai/sdk');
const rules = require('./rules.json');
const { findCJProduct } = require('./cj');
const { findZendropProduct } = require('./zendrop');

const client = new Anthropic({ apiKey: process.env.ANTHROPIC_API_KEY });

function getActiveHolidays() {
  const now = new Date();
  return rules.holidays.filter(h => {
    const holidayDate = new Date(h.date);
    const daysUntil = (holidayDate - now) / (1000 * 60 * 60 * 24);
    return daysUntil > 0 && daysUntil <= h.start_listing_days_before;
  });
}

// Step 1: Claude picks what to sell (keywords + pricing targets)
async function getProductIdeas(holiday, existingTitles = []) {
  const prompt = `You are a dropshipping buyer for HolidayShop, a holiday storefront.

Pick ${rules.products.max_per_run} products to sell for ${holiday.name} (${holiday.date}).

Rules:
- Retail price must undercut Spirit Halloween / Amazon by ~${rules.pricing.undercut_by_pct}%
- Round retail prices to .99
- Margin target: ${rules.margins.target_pct}% (minimum ${rules.margins.minimum_pct}%)
- Max shipping: ${rules.shipping.max_days_standard} days
- Skip products similar to: ${existingTitles.join(', ') || 'none'}

IMPORTANT: "search_keyword" must be SHORT (2-4 words max) and use terms that CJDropshipping actually sells.
Good examples: "halloween pumpkin light", "witch costume", "halloween skull", "ghost decoration halloween", "skeleton halloween decor"
Bad examples: "animatronic LED spider web outdoor 4ft" (too specific — CJ won't find it)

Return ONLY a JSON array. Each item:
{
  "search_keyword": "2-4 word CJDropshipping search term starting with the holiday name",
  "category": "costume|decor|fx|candy|prop|light",
  "retail_price": 34.99,
  "was_price": 49.99,
  "badge": "Best Seller|New|Sale|Fan Fav",
  "tags": ["halloween","costume"],
  "is_preorder": false,
  "ai_score": 85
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

// Step 2: For each idea, find a real CJ listing with real images
async function researchProducts(holiday, existingTitles = []) {
  const ideas = await getProductIdeas(holiday, existingTitles);
  const results = [];
  const usedPids = new Set();

  for (const idea of ideas) {
    try {
      const minMargin = rules.margins.minimum_pct;
      // Try CJ first, then Zendrop as fallback
      let match = null;
      let supplierName = 'cjdropshipping';

      try {
        match = await findCJProduct(idea.search_keyword, idea.retail_price, minMargin);
      } catch (e) {
        console.log(`CJ error for "${idea.search_keyword}": ${e.message}`);
      }

      if (!match && process.env.ZENDROP_API_KEY) {
        try {
          const zd = await findZendropProduct(idea.search_keyword, idea.retail_price, minMargin);
          if (zd) { match = { ...zd, cj_pid: null }; supplierName = 'zendrop'; }
        } catch (e) {
          console.log(`Zendrop error for "${idea.search_keyword}": ${e.message}`);
        }
      }

      if (!match) {
        console.log(`No supplier match for: ${idea.search_keyword}`);
        continue;
      }

      const pid = match.cj_pid || match.zd_id || match.image_url;
      if (usedPids.has(pid)) {
        console.log(`Duplicate skipped: ${pid}`);
        continue;
      }
      usedPids.add(pid);

      const actualMargin = Math.round(((idea.retail_price - match.cost) / idea.retail_price) * 100);
      const rawTitle = match.cj_title || match.zd_title || idea.search_keyword;

      results.push({
        title: rawTitle.length > 80 ? rawTitle.slice(0, 77) + '...' : rawTitle,
        image_url: match.image_url,
        cj_pid: match.cj_pid || null,
        zd_id: match.zd_id || null,
        category: idea.category,
        cost: match.cost,
        price: idea.retail_price,
        was_price: idea.was_price || null,
        margin_pct: actualMargin,
        ship_days: match.ship_days || rules.shipping.max_days_standard,
        supplier: supplierName,
        carrier: match.carrier || 'YunExpress',
        is_preorder: idea.is_preorder || false,
        badge: idea.badge,
        ai_score: idea.ai_score,
        tags: idea.tags,
        cj_rating: match.cj_rating || null,
        cj_reviews: match.cj_reviews || null,
      });

      // Avoid CJ rate limits
      await new Promise(r => setTimeout(r, 200));
    } catch (err) {
      console.error(`CJ lookup failed for "${idea.search_keyword}": ${err.message}`);
    }
  }

  return results;
}

function applyRules(products) {
  return products.filter(p => {
    if (p.margin_pct < rules.margins.minimum_pct) return false;
    if (p.ship_days > rules.shipping.max_days_preorder) return false;
    if (p.ai_score < rules.products.min_ai_score) return false;
    if (!p.image_url) return false; // require a real image
    return true;
  });
}

module.exports = { getActiveHolidays, researchProducts, applyRules };
