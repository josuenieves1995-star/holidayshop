const https = require('https');

const CJ_BASE = 'developers.cjdropshipping.com';
const CJ_PREFIX = '/api2.0/v1';
let _token = null;
let _tokenExpiry = 0;

function cjRequest(method, path, body = null, token = null) {
  return new Promise((resolve, reject) => {
    const data = body ? JSON.stringify(body) : '';
    const headers = {
      'Content-Type': 'application/json',
    };
    if (token) headers['CJ-Access-Token'] = token;
    if (data) headers['Content-Length'] = Buffer.byteLength(data);

    const req = https.request({ hostname: CJ_BASE, path, method, headers }, res => {
      let raw = '';
      res.on('data', c => raw += c);
      res.on('end', () => {
        try { resolve(JSON.parse(raw)); }
        catch (e) { reject(new Error(`CJ parse error: ${raw.slice(0, 200)}`)); }
      });
    });
    req.on('error', reject);
    if (data) req.write(data);
    req.end();
  });
}

async function getToken() {
  if (_token && Date.now() < _tokenExpiry) return _token;

  const res = await cjRequest('POST', `${CJ_PREFIX}/authentication/getAccessToken`, {
    apiKey: (process.env.CJ_API_KEY || '').trim()
  });

  if (!res.result || !res.data?.accessToken) {
    throw new Error(`CJ auth failed: ${JSON.stringify(res)}`);
  }

  _token = res.data.accessToken;
  // tokens last 24h — refresh every 23h
  _tokenExpiry = Date.now() + 23 * 60 * 60 * 1000;
  return _token;
}

// Search CJ for products matching a keyword, returns top results with images
async function searchCJProducts(keyword, pageSize = 20) {
  const token = await getToken();
  const params = new URLSearchParams({
    productNameEn: keyword,
    pageNum: 1,
    pageSize,
  });
  const res = await cjRequest('GET', `${CJ_PREFIX}/product/list?${params}`, null, token);

  if (!res.result || !res.data?.list) return [];
  return res.data.list;
}

// Get full product detail (includes all images, variants, real supplier cost)
async function getCJProductDetail(pid) {
  const token = await getToken();
  const res = await cjRequest('GET', `${CJ_PREFIX}/product/query?pid=${pid}`, null, token);
  if (!res.result || !res.data) return null;
  return res.data;
}

// Pick best image from a CJ product (primary image first)
function pickImage(product) {
  if (product.productImageSet) {
    const imgs = product.productImageSet.split(',').map(s => s.trim()).filter(Boolean);
    if (imgs.length) return imgs[0];
  }
  if (product.productImage) return product.productImage;
  return null;
}

// Primary holiday names — CJ title must include at least one
const PRIMARY_TERMS = [
  'halloween', 'christmas', 'xmas', 'thanksgiving', 'valentine',
  'st patrick', "new year's", 'holiday party',
  '4th of july', 'july 4', 'independence day', 'patriotic', 'american flag',
  'fourth of july', 'usa flag', 'memorial day', 'labor day'
];

// Strongly holiday-specific props — acceptable on their own
const PROP_TERMS = [
  'pumpkin', 'skeleton', 'skull', 'witch', 'ghost', 'zombie', 'vampire',
  'spooky', 'haunted', 'cauldron', 'graveyard', 'tombstone', 'animatronic',
  'fog machine', 'trick or treat', 'jack-o-lantern'
];

// Check that a CJ product title is actually holiday-relevant
function isRelevant(productTitle) {
  const title = (productTitle || '').toLowerCase();
  return PRIMARY_TERMS.some(t => title.includes(t)) ||
         PROP_TERMS.some(t => title.includes(t));
}

// Find best CJ listing for a given keyword + target retail price
// Returns null if nothing qualifies
async function findCJProduct(keyword, targetRetailPrice, minMarginPct) {
  const results = await searchCJProducts(keyword, 20);
  if (!results.length) return null;

  // Filter to products where supplier cost allows target margin
  // CJ sellPrice is their listed price (our cost)
  const maxCost = targetRetailPrice * (1 - minMarginPct / 100);

  const candidates = results
    .filter(p => {
      const cost = parseFloat(p.sellPrice || p.productPrice || 999);
      if (cost <= 0 || cost > maxCost) return false;
      // Must be relevant to what we searched for
      if (!isRelevant(p.productNameEn)) return false;
      return true;
    })
    .sort((a, b) => {
      // Prefer higher rated, more reviewed
      const scoreA = parseFloat(a.productEvaluation || 0) * Math.log(parseFloat(a.evaluateNum || 1) + 1);
      const scoreB = parseFloat(b.productEvaluation || 0) * Math.log(parseFloat(b.evaluateNum || 1) + 1);
      return scoreB - scoreA;
    });

  if (!candidates.length) return null;

  const best = candidates[0];
  const image = pickImage(best);
  const cost = parseFloat(best.sellPrice || best.productPrice);

  return {
    cj_pid: best.pid,
    cj_title: best.productNameEn,
    image_url: image,
    cost: parseFloat(cost.toFixed(2)),
    cj_rating: parseFloat(best.productEvaluation || 0),
    cj_reviews: parseInt(best.evaluateNum || 0),
  };
}

module.exports = { searchCJProducts, getCJProductDetail, findCJProduct, pickImage };
