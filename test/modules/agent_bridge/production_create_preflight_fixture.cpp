#include <stdint.h>
#include <stdio.h>
#include <set>
#include <string>
#include <vector>
#ifndef PRODUCTION_CREATE_PREFLIGHT_AVAILABLE
int main(){puts("PRODUCTION_CREATE_PREFLIGHT_UNAVAILABLE fixture_only=1");return 1;}
#else
struct ConstructionView{};struct ProductionChoiceRow{unsigned index=0;uint64_t id=0;std::string name;bool supported=false,already=false;};
bool linesOk=true,choicesOk=true;std::vector<ProductionChoiceRow> data;
bool ProductionNewLineVariants(const ConstructionView&,std::set<uintptr_t>&){return linesOk;}
bool ProductionNewChoicesRead(const ConstructionView&,const std::set<uintptr_t>&,std::vector<ProductionChoiceRow>&out){out=data;return choicesOk;}
// @PRODUCTION_PREFLIGHT_FUNCTION@
void init(){linesOk=choicesOk=true;data.clear();ProductionChoiceRow a;a.index=0;a.supported=true;data.push_back(a);ProductionChoiceRow b;b.index=1;b.supported=false;data.push_back(b);}
int main(){ConstructionView v;init();if(!ProductionNewCreateAllowed(v,0))return 1;
 init();if(ProductionNewCreateAllowed(v,1))return 2;
 init();if(ProductionNewCreateAllowed(v,2))return 3;
 init();linesOk=false;if(ProductionNewCreateAllowed(v,0))return 4;
 init();choicesOk=false;if(ProductionNewCreateAllowed(v,0))return 5;
 init();data[0].already=true;if(ProductionNewCreateAllowed(v,0))return 6;
 init();data[0].index=1;if(ProductionNewCreateAllowed(v,0))return 7;
 init();data.clear();if(ProductionNewCreateAllowed(v,0))return 8;
 puts("PRODUCTION_CREATE_PREFLIGHT_OK cases=8 fixture_only=1");return 0;}
#endif
