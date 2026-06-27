const https = require('https');

const ZD_BASE = 'api.zendrop.com';

function zdRequest(method, path, body = null) {
  return new Promise((resolve, reject) => {
    const data = body ? JSON.stringify(body) : '';
    const headers = {
      'Authorization': `Bearer ${(process.env.ZENDROP_API_KEY || '').trim()}`,
      'Content-Type': 'application/json',
      'Accept': 'application/json',
    };
    if (data) headers['Content-Length'] = Buffer.byteLength(data);

    const req = https.request({ hostname: ZD_BASE, path, method, headers }, res => {
      let raw = '';
      res.on('data', c => raw += c);
      res.on('end', () => {
        try { resolve({ status: res.statusCode, body: JSON.parse(raw) }); }
        catch (e) { reject(new Error(`Zendrop parse error: ${raw.slice(0, 200)}`)); }
      });
    });
    req.on('error', reject);
    if (data) req.write(data);
    req.end();
  });
}

// Search Zendrop catalog by keyword
async function searchZendropProducts(keyword, page = 1, limit = 20) {
  const params = new URLSearchParams({ search: keyword, page, limit });
  const res = await zdRequest('GET', `/api/products?${params}`);
  if (res.status !== 200) {
    throw new Error(`Zendrop search failed: ${res.status} ${JSON.stringify(res.body).slice(0, 200)}`);
  }
  return res.body.data || res.body.products || res.body || [];
}

// Pick best image from a Zendrop product
function pickZdImage(product) {
  if (product.images && product.images.length) return product.images[0].src || product.images[0];
  if (product.image) return product.image.src || product.image;
  if (product.thumbnail) return product.thumbnail;
  return null;
}

// Get supplier cost from a Zendrop product
function getZdCost(product) {
  const v = product.variants?.[0];
  if (v) {
    const cost = parseFloat(v.cost || v.price || 0);
    if (cost > 0) return cost;
  }
  return parseFloat(product.cost || product.price || 0);
}

// Find best Zendrop listing for a keyword + target retail price
async function findZendropProduct(keyword, targetRetailPrice, minMarginPct) {
  const results = await searchZendropProducts(keyword, 1, 20);
  if (!Array.isArray(results) || !results.length) return null;

  const maxCost = targetRetailPrice * (1 - minMarginPct / 100);

  const candidates = results.filter(p => {
    const cost = getZdCost(p);
    return cost > 0 && cost <= maxCost;
  }).sort((a, b) => getZdCost(a) - getZdCost(b));

  if (!candidates.length) return null;

  const best = candidates[0];
  const image = pickZdImage(best);
  const cost = getZdCost(best);

  return {
    zd_id: best.id,
    zd_title: best.title || best.name,
    image_url: image,
    cost: parseFloat(cost.toFixed(2)),
    ship_days: 3, // Zendrop US warehouse ships 2-5 days
    carrier: 'USPS',
  };
}

module.exports = { searchZendropProducts, findZendropProduct, pickZdImage };
