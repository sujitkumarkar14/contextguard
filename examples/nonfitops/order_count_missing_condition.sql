-- Invalid: missing required status = 'completed' predicate.
SELECT COUNT(DISTINCT order_id) AS completed_orders
FROM sales.orders
WHERE order_date >= @start_date
  AND order_date < @end_date;
