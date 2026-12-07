#ifndef HOI4_AGENT_FALLBACK_CHECK_MATH_H
#define HOI4_AGENT_FALLBACK_CHECK_MATH_H

#include <algorithm>
#include <set>
#include <vector>

// Check that new fallback orders collectively cover every requested province
// while ignoring any order that contains unrequested provinces.
inline bool FallbackOrdersMatchRequested(
    const std::vector<std::vector<unsigned>>& newFallbackOrders,
    const std::set<unsigned>& expectedProvinces) {
    if (expectedProvinces.empty()) return false;
    std::set<unsigned> covered;
    for (const auto& orderProvinces : newFallbackOrders) {
        if (orderProvinces.empty()) continue;
        bool allExpected = std::all_of(orderProvinces.begin(), orderProvinces.end(), [&](unsigned p) {
            return expectedProvinces.count(p) != 0;
        });
        if (!allExpected) continue;
        covered.insert(orderProvinces.begin(), orderProvinces.end());
    }
    return covered == expectedProvinces;
}

#endif
