import csv

print("Enter measured throughput for each traffic class (Mbps)")

high = float(input("High priority (port 5001): "))
medium = float(input("Medium priority (port 5002): "))
low = float(input("Low priority (port 5003): "))

values = [high, medium, low]

if any(value < 0 for value in values):
    raise ValueError("Throughput cannot be negative.")

total = sum(values)
sum_squares = sum(value ** 2 for value in values)

if sum_squares == 0:
    print("Cannot calculate fairness when all throughputs are zero.")
else:
    fairness = total ** 2 / (3 * sum_squares)

    print("\n--- QoS Fairness Analysis ---")
    print(f"High-priority throughput:   {high:.3f} Mbps")
    print(f"Medium-priority throughput: {medium:.3f} Mbps")
    print(f"Low-priority throughput:    {low:.3f} Mbps")
    print(f"Jain's Fairness Index:      {fairness:.4f}")

    with open("fairness_results.csv", "w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["Traffic Class", "Throughput (Mbps)"])
        writer.writerow(["High (5001)", high])
        writer.writerow(["Medium (5002)", medium])
        writer.writerow(["Low (5003)", low])
        writer.writerow(["Jain's Fairness Index", fairness])

    print("\nResults saved to fairness_results.csv")
