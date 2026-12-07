
#define CHECK(x) do{++cases;if(!(x)){printf("FUEL_FAIL case=%u\n",cases);return 2;}}while(0)
int main(){unsigned cases=0;CHECK(FuelNonnegative(0));CHECK(!FuelNonnegative(-1));CHECK(FuelNonnegative(100000000000ll));CHECK(!FuelNonnegative(100000000001ll));CHECK(FuelStockValid(0,0));CHECK(FuelStockValid(9314304000ll,9314304000ll));CHECK(!FuelStockValid(-1,1));CHECK(!FuelStockValid(2,1));CHECK(!FuelStockValid(0,-1));CHECK(!FuelStockValid(0,9000000000001ll));CHECK(FuelToQ15(100000)==32768);CHECK(FuelToQ15(12480000)==4089446);CHECK(FuelToQ15(2400000000000000000ll)==786432000000000000ll);CHECK(FuelToQ15(0)==0);
printf("FUEL_ACTUAL_MATH_OK cases=%u fixture_only=1\n",cases);return 0;}
