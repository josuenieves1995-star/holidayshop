const { searchCJProducts } = require('../lib/cj');
const rules = require('../lib/rules.json');

const HOLIDAY_TERMS = [
  'halloween', 'christmas', 'xmas', 'thanksgiving', 'valentine', 'st patrick',
  'new year', 'holiday', 'costume', 'skeleton', 'skull', 'witch', 'pumpkin',
  'ghost', 'spider', 'zombie', 'vampire', 'horror', 'spooky', 'haunted',
  'candy', 'trick', 'treat', 'bat', 'cauldron', 'graveyard', 'tombstone',
  'animatronic', 'inflatable', 'fog machine', 'strobe', 'led skull', 'lantern'
];

module.exports = async function handler(req, res) {
  if (req.headers['authorization'] !== `Bearer ${process.env.AGENT_SECRET}`) {
    return res.status(401).json({ error: 'Unauthorized' });
  }

  try {
    const keyword = req.query.q || 'halloween pumpkin';
    const targetRetailPrice = parseFloat(req.query.price || '24.99');
    const minMarginPct = rules.margins.minimum_pct;
    const maxCost = targetRetailPrice * (1 - minMarginPct / 100);

    const raw = await searchCJProducts(keyword, 20);

    const traced = raw.map(p => {
      const sellPriceRaw = p.sellPrice;
      const productPriceRaw = p.productPrice;
      const costStr = sellPriceRaw || productPriceRaw || '999';
      const cost = parseFloat(costStr);
      const title = (p.productNameEn || '').toLowerCase();
      const relevant = HOLIDAY_TERMS.some(t => title.includes(t));
      const matchedTerm = HOLIDAY_TERMS.find(t => title.includes(t));

      return {
        title: p.productNameEn,
        sellPrice: sellPriceRaw,
        productPrice: productPriceRaw,
        costParsed: cost,
        maxCost,
        passesMarginFilter: cost > 0 && cost <= maxCost,
        isRelevant: relevant,
        matchedTerm,
        image: p.productImage || (p.productImageSet || '').split(',')[0],
        wouldPass: cost > 0 && cost <= maxCost && relevant,
      };
    });

    const passing = traced.filter(t => t.wouldPass);

    return res.status(200).json({
      keyword,
      targetRetailPrice,
      maxCost,
      minMarginPct,
      totalResults: raw.length,
      passing: passing.length,
      items: traced,
    });
  } catch (err) {
    return res.status(500).json({ error: err.message, stack: err.stack });
  }
};
