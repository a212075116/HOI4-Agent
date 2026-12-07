#include <stdio.h>
#include <set>
#include <vector>

#include "fallback_check_math.h"

#define CHECK(expr)                                                          \
    do {                                                                     \
        if (!(expr)) {                                                       \
            printf("FAIL line=%d: %s\n", __LINE__, #expr);                   \
            return 1;                                                        \
        }                                                                    \
        ++cases;                                                             \
    } while (0)

int main() {
    int cases = 0;
    const std::set<unsigned> expected = {11891u, 3772u, 770u};

    // Negative 1: requested 3 provinces, read back only 1 province.
    CHECK(!FallbackOrdersMatchRequested({{3772u}}, expected));

    // Negative 2: requested 3 provinces, read back only 2 provinces.
    CHECK(!FallbackOrdersMatchRequested({{11891u, 3772u}}, expected));

    // Negative 3: requested 3 provinces, read back 3 provinces with an unrequested province.
    CHECK(!FallbackOrdersMatchRequested({{11891u, 3772u, 9999u}}, expected));

    // Positive 4: requested 3 provinces, single order covers all 3 out of order.
    CHECK(FallbackOrdersMatchRequested({{770u, 11891u, 3772u}}, expected));

    // Positive 5: requested 3 provinces, split across two new fallback orders.
    CHECK(FallbackOrdersMatchRequested({{11891u, 3772u}, {770u}}, expected));

    // Extra edge cases: empty inputs, superset with unrequested province, duplicate single province.
    CHECK(!FallbackOrdersMatchRequested({}, expected));
    CHECK(!FallbackOrdersMatchRequested({{11891u, 3772u, 770u}}, {}));
    CHECK(!FallbackOrdersMatchRequested({{11891u, 3772u, 770u, 9999u}}, expected));
    CHECK(!FallbackOrdersMatchRequested({{11891u, 3772u}, {770u, 9999u}}, expected));
    CHECK(!FallbackOrdersMatchRequested({{3772u, 3772u, 3772u}}, expected));
    CHECK(FallbackOrdersMatchRequested({{11891u, 3772u, 770u}, {9999u}}, expected));

    printf("FALLBACK_COMPLETION_FIXTURE_OK cases=%d\n", cases);
    return 0;
}
