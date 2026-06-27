const { findCJProduct, searchCJProducts } = require('../lib/cj');
const { getActiveHolidays } = require('../lib/research');
const rules = require('../lib/rules.json');
const Anthropic = require('@anthropic-ai/sdk');

module.exports = async function handler(req, res) {
  if (req.headers['authorization'] !== `Bearer ${process.env.AGENT_SECRET}`) {
    return res.status(401).json({ error: 'Unauthorized' });
  }

  try {
    // Show active holidays
    const holidays = getActiveHolidays();

    // Raw CJ search for a keyword
    const keyword = req.query.q || 'halloween pumpkin decoration';
    const raw = await searchCJProducts(keyword, 10);

    const minMargin = rules.margins.minimum_pct;
    const testRetailPrice = parseFloat(req.query.price || '24.99');
    const maxCost = testRetailPrice * (1 - minMargin / 100);

    const mapped = raw.map(p => {
      const costRaw = p.sellPrice || p.productPrice || '';
      // Take max of range (e.g. "5.64 -- 10.12" → 10.12)
      const costNum = costRaw.includes('--')
        ? parseFloat(costRaw.split('--').pop().trim())
        : parseFloat(costRaw);
      return {
        title: p.productNameEn,
        costRaw,
        costUsed: costNum,
        maxCostAllowed: maxCost,
        passesMargin: costNum <= maxCost,
        image: p.productImage || (p.productImageSet || '').split(',')[0],
        rating: p.productEvaluation,
        reviews: p.evaluateNum,
      };
    });

    // Also test findCJProduct end-to-end
    const found = await findCJProduct(keyword, testRetailPrice, minMargin);

    return res.status(200).json({
      activeHolidays: holidays.map(h => h.name),
      keyword,
      testRetailPrice,
      maxCostAllowed: maxCost,
      rawCount: raw.length,
      items: mapped,
      findCJResult: found,
    });
  } catch (err) {
    return res.status(500).json({ error: err.message, stack: err.stack });
  }
};
