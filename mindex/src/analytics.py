"""Compute analytics using pandas and save results to output/analytics.json

Analytics:
1. Top 5 stores by net revenue in the most recent 30-day window (returns reduce revenue).
2. Month-over-month revenue change (%) by product category.
3. Return rate by store (return transactions ÷ total transactions) and flag >10%.
4. Average transaction value by region (exclude return transactions).
5. Top 10 customers by lifetime spend (exclude guest/anonymous customer_id == '-1').

Run as a module or import `run_analytics()`.
"""
from pathlib import Path
import sqlite3
import pandas as pd
import json


def run_analytics(db_path: str = 'output/warehouse.db', out_path: str = 'output/analytics.json') -> None:
    db = Path(db_path)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(db)

    # Load tables
    fs = pd.read_sql('SELECT * FROM fact_sales', conn, parse_dates=['transaction_date'])
    stores = pd.read_sql('SELECT * FROM dim_store', conn)
    products = pd.read_sql('SELECT * FROM dim_product', conn)

    conn.close()

    # Ensure correct dtypes
    fs['transaction_date'] = pd.to_datetime(fs['transaction_date'], errors='coerce')
    fs['quantity'] = pd.to_numeric(fs['quantity'], errors='coerce').fillna(0)
    fs['unit_price'] = pd.to_numeric(fs['unit_price'], errors='coerce').fillna(0.0)
    fs['total_amount'] = pd.to_numeric(fs['total_amount'], errors='coerce').fillna(fs['quantity'] * fs['unit_price'])
    fs['line_total'] = fs['quantity'] * fs['unit_price']
    fs['returns'] = pd.to_numeric(fs['returns'], errors='coerce').fillna(0).astype(int)

    # 1) Top 5 stores by net revenue in the most recent 30-day window
    max_date = fs['transaction_date'].max()
    if pd.isna(max_date):
        last30_net = []
    else:
        start = max_date - pd.Timedelta(days=29)
        mask = fs['transaction_date'] >= start
        last30 = fs.loc[mask]
        agg = last30.groupby('store_id', as_index=False).agg(net_revenue=('line_total', 'sum'))
        agg = agg.merge(stores[['store_id','store_name']], on='store_id', how='left')
        agg['net_revenue'] = agg['net_revenue'].round(2)
        last30_net = agg.sort_values('net_revenue', ascending=False).head(5).to_dict(orient='records')

    # 2) Month-over-month revenue change (%) by product category
    # Prepare category mapping
    prod_cat = products[['id','category']].rename(columns={'id':'product_id'})
    # fact_sales.product_id references dim_product.id
    df_cat = fs.merge(prod_cat, on='product_id', how='left')
    df_cat['year_month'] = df_cat['transaction_date'].dt.to_period('M').astype(str)
    monthly = (
        df_cat.groupby(['category','year_month'], dropna=False)
        .agg(revenue=('line_total','sum'))
        .reset_index()
        .sort_values(['category','year_month'])
    )
    # pct change within category
    monthly['revenue'] = monthly['revenue'].round(2)
    monthly['pct_change'] = monthly.groupby('category')['revenue'].pct_change().multiply(100).round(2)
    mom_by_category = monthly.fillna({'category':'(none)'}).to_dict(orient='records')

    # 3) Return rate by store (flag >10%)
    store_counts = (
        fs.groupby('store_id')
        .agg(total_transactions=('transaction_id','count'), returns_transactions=('returns','sum'))
        .reset_index()
    )
    store_counts['return_rate'] = (store_counts['returns_transactions'] / store_counts['total_transactions']).round(4)
    store_counts = store_counts.merge(stores[['store_id','store_name','region']], on='store_id', how='left')
    store_counts['flag_high_return_rate'] = store_counts['return_rate'] > 0.10
    return_rate_by_store = store_counts.sort_values('return_rate', ascending=False).to_dict(orient='records')

    # 4) Average transaction value by region (exclude return transactions)
    non_returns = fs[fs['returns'] == 0].copy()
    non_returns = non_returns.merge(stores[['store_id','region']], on='store_id', how='left')
    avg_by_region = (
        non_returns.groupby('region', dropna=False)
        .agg(avg_transaction_value=('total_amount','mean'), transaction_count=('transaction_id','count'))
        .reset_index()
    )
    avg_by_region['avg_transaction_value'] = avg_by_region['avg_transaction_value'].round(2)
    avg_by_region = avg_by_region.to_dict(orient='records')

    # 5) Top 10 customers by lifetime spend (exclude guest '-1')
    cust = fs[~fs['customer_id'].isin([None,'', '-1'])].copy()
    cust_agg = (
        cust.groupby('customer_id')
        .agg(lifetime_spend=('total_amount','sum'), transaction_count=('transaction_id','count'))
        .reset_index()
    )
    cust_agg['avg_order_value'] = (cust_agg['lifetime_spend'] / cust_agg['transaction_count']).round(2)
    cust_agg['lifetime_spend'] = cust_agg['lifetime_spend'].round(2)
    top10_customers = cust_agg.sort_values('lifetime_spend', ascending=False).head(10).to_dict(orient='records')

    # Compose output
    analytics = {
        'top5_stores_net_revenue': last30_net,
        'month_over_month_revenue_by_category': mom_by_category,
        'return_rate_by_store': return_rate_by_store,
        'avg_transaction_value_by_region': avg_by_region,
        'top10_customers_by_lifetime_spend': top10_customers,
    }

    # JSON serialization: convert numpy types
    def convert(obj):
        if hasattr(obj, 'tolist'):
            return obj.tolist()
        raise TypeError

    out.write_text(json.dumps(analytics, default=convert, indent=2))


if __name__ == '__main__':
    run_analytics()
