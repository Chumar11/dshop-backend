from rest_framework import serializers

from dashboard.models import Orders, OrderLine, Products, productImages


class OrderlineConsignmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderLine
        fields = ['order_id','shipping_method','shipping_tracking','weight','cubic']

class OrderListSerializer(serializers.ModelSerializer):
    date_placed = serializers.SerializerMethodField()
    date_invoiced = serializers.SerializerMethodField()
    order_total = serializers.SerializerMethodField()

    class Meta:
        model = Orders
        fields = ['id', 'order_id', 'customer_ref_1', 'email', 'order_status', 'date_placed', 'date_invoiced',
                  'grand_total','order_total']
    def get_order_total(self, obj):
        or_pay = obj.order_payment.amount if obj.order_payment else None
        if or_pay:
            return or_pay
        else:
            return 0.00
    def get_date_placed(self, obj):
        if obj.date_placed:
            return obj.date_placed.strftime("%m/%d/%Y, %H:%M:%S")
        else:
            return None

    def get_date_invoiced(self, obj):
        if obj.date_invoiced:
            return obj.date_invoiced.strftime("%m/%d/%Y, %H:%M:%S")
        else:
            return None


class OrderDataSerailizer(serializers.ModelSerializer):
    orderline = serializers.SerializerMethodField()
    total_amount_owed = serializers.SerializerMethodField()
    # date_placed =  serializers.SerializerMethodField()

    class Meta:
        model = Orders
        fields = "__all__"

    def get_orderline(self, obj):
        if obj.order_id:
            orderline_list = OrderLine.objects.filter(order_id=obj.order_id)
            orderline_serializer = OrderlineSerializer(orderline_list, many=True)
            for data in orderline_serializer.data:
                product = Products.objects.filter(sku=data["sku"]).first()
                print("product",product.sku)
                images = productImages.objects.filter(sku=product.sku).first()
                if images:
                    data["image"] = images.image
            return orderline_serializer.data
        else:
            return []

    def get_total_amount_owed(self, obj):
        or_pay = obj.order_payment.amount if obj.order_payment else None
        if or_pay:
            return or_pay
        else:
            return  0.00

    # def get_date_placed(self,obj):
    #     if obj.date_placed:
    #         return obj.date_placed.strftime('%d-%M-%Y')
    #     else:
    #         None



class OrderlineSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderLine
        fields = "__all__"
