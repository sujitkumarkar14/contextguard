-- Valid portable order_count audit example (offline).
SELECT COUNT(DISTINCT order_id) AS completed_orders
FROM sales.orders
WHERE status = 'completed'
  AND order_date >= @start_date
  AND order_date < @end_date;
