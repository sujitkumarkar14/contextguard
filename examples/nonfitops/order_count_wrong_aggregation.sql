-- Invalid: COUNT without DISTINCT violates count_distinct contract.
SELECT COUNT(order_id) AS completed_orders
FROM sales.orders
WHERE status = 'completed'
  AND order_date >= @start_date
  AND order_date < @end_date;
