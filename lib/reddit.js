const https = require('https');

// Reddit OAuth2 — password grant (script app)
async function getRedditToken() {
  const creds = Buffer.from(
    `${process.env.REDDIT_CLIENT_ID}:${process.env.REDDIT_CLIENT_SECRET}`
  ).toString('base64');

  return new Promise((resolve, reject) => {
    const body = new URLSearchParams({
      grant_type: 'password',
      username: process.env.REDDIT_USERNAME,
      password: process.env.REDDIT_PASSWORD,
    }).toString();

    const req = https.request({
      hostname: 'www.reddit.com',
      path: '/api/v1/access_token',
      method: 'POST',
      headers: {
        'Authorization': `Basic ${creds}`,
        'Content-Type': 'application/x-www-form-urlencoded',
        'User-Agent': `HolidayShop/1.0 by ${process.env.REDDIT_USERNAME}`,
        'Content-Length': Buffer.byteLength(body),
      }
    }, res => {
      let raw = '';
      res.on('data', c => raw += c);
      res.on('end', () => {
        const data = JSON.parse(raw);
        if (!data.access_token) reject(new Error(`Reddit auth failed: ${raw}`));
        else resolve(data.access_token);
      });
    });
    req.on('error', reject);
    req.write(body);
    req.end();
  });
}

async function redditPost(token, subreddit, title, text, url = null) {
  return new Promise((resolve, reject) => {
    const params = {
      sr: subreddit,
      kind: url ? 'link' : 'self',
      title,
      resubmit: true,
      nsfw: false,
    };
    if (url) params.url = url;
    else params.text = text;

    const body = new URLSearchParams(params).toString();

    const req = https.request({
      hostname: 'oauth.reddit.com',
      path: '/api/submit',
      method: 'POST',
      headers: {
        'Authorization': `Bearer ${token}`,
        'User-Agent': `HolidayShop/1.0 by ${process.env.REDDIT_USERNAME}`,
        'Content-Type': 'application/x-www-form-urlencoded',
        'Content-Length': Buffer.byteLength(body),
      }
    }, res => {
      let raw = '';
      res.on('data', c => raw += c);
      res.on('end', () => resolve(JSON.parse(raw)));
    });
    req.on('error', reject);
    req.write(body);
    req.end();
  });
}

module.exports = { getRedditToken, redditPost };
