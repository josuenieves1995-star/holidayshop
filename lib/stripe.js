const Stripe = require('stripe');

const stripe = new Stripe(process.env.STRIPE_SECRET_KEY);

// Creates a Stripe product + price + payment link for a researched product.
// Returns the payment link URL.
async function createStripeProduct(product, holiday) {
  // 1. Create the product
  const productData = {
    name: product.title,
    description: `${holiday.name} ${product.category} — Ships in ${product.ship_days} days with tracking. 30-day returns.`,
    metadata: {
      holiday: holiday.name,
      category: product.category,
      supplier: product.supplier,
      ship_days: String(product.ship_days),
      is_preorder: String(product.is_preorder),
      ai_score: String(product.ai_score)
    }
  };
  // Attach real supplier image to Stripe product if available
  if (product.image_url) productData.images = [product.image_url];
  const stripeProduct = await stripe.products.create(productData);

  // 2. Create a price for it (Stripe uses cents)
  const stripePrice = await stripe.prices.create({
    product: stripeProduct.id,
    unit_amount: Math.round(product.price * 100),
    currency: 'usd'
  });

  // 3. Create a payment link
  const paymentLink = await stripe.paymentLinks.create({
    line_items: [{ price: stripePrice.id, quantity: 1 }],
    allow_promotion_codes: true,
    shipping_address_collection: {
      allowed_countries: ['US']
    },
    after_completion: {
      type: 'redirect',
      redirect: { url: `${process.env.STORE_URL || 'https://holidayshop.vercel.app'}?order=success` }
    },
    metadata: {
      product_title: product.title,
      holiday: holiday.name
    }
  });

  return {
    stripe_product_id: stripeProduct.id,
    stripe_price_id: stripePrice.id,
    stripe_payment_link: paymentLink.url
  };
}

// Archives a Stripe product (soft delete — deactivates payment link)
async function archiveStripeProduct(stripeProductId) {
  await stripe.products.update(stripeProductId, { active: false });
}

module.exports = { createStripeProduct, archiveStripeProduct };
